"""
CANHATTI Koordinasyon Merkezi Paneli
------------------------------------
Toplanma alanlarındaki Meshtastic düğümlerinden gelen yardım çağrılarını
harita ve tablo üzerinde öncelik sırasıyla gösterir.

İki çalışma modu vardır:
  - Simülasyon: Kart olmadan, rastgele üretilen mesajlarla çalışır.
  - Meshtastic (USB): Bilgisayara USB ile bağlı merkez kartından gelen
    gerçek mesajları okur ve gönderene onay mesajı yollar.

Çalıştırmak için:  streamlit run app.py
"""

import random
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

# ---------------------------------------------------------------------------
# Ayarlar
# ---------------------------------------------------------------------------

VERITABANI = Path(__file__).with_name("canhatti.db")

# Çal (Denizli) civarı; haritanın başlangıç merkezi
MERKEZ_KONUM = (38.0830, 29.3990)

# Toplanma alanlarındaki düğümler (simülasyon için örnek konumlar).
# Gerçek kurulumda bu liste düğümlerin bilinen konumlarıyla doldurulur.
DUGUMLER = {
    "D1": {"ad": "Toplanma Alanı 1", "konum": (38.0855, 29.3955)},
    "D2": {"ad": "Toplanma Alanı 2", "konum": (38.0800, 29.4050)},
    "D3": {"ad": "Toplanma Alanı 3", "konum": (38.0880, 29.4060)},
}

# Durum kodları: kod -> (açıklama, öncelik [küçük = acil], harita rengi)
DURUMLAR = {
    "E": ("Enkaz altında", 1, "red"),
    "Y": ("Yaralı var", 2, "orange"),
    "S": ("Su / ilaç gerekli", 3, "blue"),
    "G": ("Güvendeyim", 4, "green"),
}

# ---------------------------------------------------------------------------
# Mesaj biçimi
# ---------------------------------------------------------------------------
# Düğümler mesajı tek satırlık metin olarak gönderir (Meshtastic TEXTMSG):
#
#   CH|<mesaj_id>|<dugum_id>|<durum_kodu>|<kisi_sayisi>|<not>
#
# Örnek:  CH|a7f3|D1|E|2|Cumhuriyet Cd. 3. blok
#
# Konum, düğümün bilinen konumundan alınır (tarayıcı, internetsiz
# HTTP sayfasında telefonun GPS konumunu vermez). İsteğe bağlı olarak
# mesajın sonuna "|enlem|boylam" eklenebilir (T-Beam gibi GPS'li kartlar).


def mesaj_coz(metin: str):
    """CH| ile başlayan metni sözlüğe çevirir; biçim hatalıysa None döner."""
    parcalar = metin.strip().split("|")
    if len(parcalar) < 6 or parcalar[0] != "CH":
        return None
    _, mesaj_id, dugum_id, kod, kisi, not_ = parcalar[:6]
    if kod not in DURUMLAR:
        return None
    try:
        kisi = int(kisi)
    except ValueError:
        kisi = 1

    enlem, boylam = DUGUMLER.get(dugum_id, {}).get("konum", MERKEZ_KONUM)
    if len(parcalar) >= 8:
        try:
            enlem, boylam = float(parcalar[6]), float(parcalar[7])
        except ValueError:
            pass

    return {
        "mesaj_id": mesaj_id,
        "dugum_id": dugum_id,
        "kod": kod,
        "kisi": kisi,
        "not_": not_,
        "enlem": enlem,
        "boylam": boylam,
    }


# ---------------------------------------------------------------------------
# Veritabanı
# ---------------------------------------------------------------------------

def db_baglan():
    baglanti = sqlite3.connect(VERITABANI, check_same_thread=False)
    baglanti.execute(
        """CREATE TABLE IF NOT EXISTS mesajlar (
               mesaj_id TEXT PRIMARY KEY,
               zaman    TEXT,
               dugum_id TEXT,
               kod      TEXT,
               kisi     INTEGER,
               not_     TEXT,
               enlem    REAL,
               boylam   REAL,
               durum    TEXT DEFAULT 'Yeni'
           )"""
    )
    return baglanti


def mesaj_kaydet(mesaj: dict) -> bool:
    """Mesajı kaydeder. Aynı kimlikli mesaj daha önce geldiyse kaydetmez
    (mesh ağında aynı mesaj birden fazla yoldan gelebilir)."""
    with db_baglan() as b:
        imlec = b.execute(
            """INSERT OR IGNORE INTO mesajlar
               (mesaj_id, zaman, dugum_id, kod, kisi, not_, enlem, boylam)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                mesaj["mesaj_id"],
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                mesaj["dugum_id"],
                mesaj["kod"],
                mesaj["kisi"],
                mesaj["not_"],
                mesaj["enlem"],
                mesaj["boylam"],
            ),
        )
        return imlec.rowcount == 1


def mesajlari_getir() -> pd.DataFrame:
    with db_baglan() as b:
        df = pd.read_sql_query("SELECT * FROM mesajlar", b)
    if df.empty:
        return df
    df["oncelik"] = df["kod"].map(lambda k: DURUMLAR[k][1])
    df["durum_aciklama"] = df["kod"].map(lambda k: DURUMLAR[k][0])
    return df.sort_values(["oncelik", "zaman"], ascending=[True, False])


def durum_guncelle(mesaj_id: str, durum: str):
    with db_baglan() as b:
        b.execute("UPDATE mesajlar SET durum = ? WHERE mesaj_id = ?", (durum, mesaj_id))


def tumunu_sil():
    with db_baglan() as b:
        b.execute("DELETE FROM mesajlar")


# ---------------------------------------------------------------------------
# Simülasyon
# ---------------------------------------------------------------------------

ORNEK_NOTLAR = [
    "Cumhuriyet Cd. 3. blok",
    "Okulun arkasındaki bina",
    "Cami yanı, 2. kat",
    "Pazar yeri girişi",
    "Yaşlı bir kişi var",
    "",
]


def rastgele_mesaj_metni() -> str:
    """Bir düğümden geliyormuş gibi rastgele bir CH| mesajı üretir."""
    dugum_id = random.choice(list(DUGUMLER))
    kod = random.choices(list(DURUMLAR), weights=[2, 3, 3, 4])[0]
    mesaj_id = f"{random.getrandbits(16):04x}"
    kisi = random.randint(1, 5)
    not_ = random.choice(ORNEK_NOTLAR)
    # Kişiler düğümün Wi-Fi menzilinde olduğu için konuma küçük bir sapma ekliyoruz
    enlem, boylam = DUGUMLER[dugum_id]["konum"]
    enlem += random.uniform(-0.0006, 0.0006)
    boylam += random.uniform(-0.0006, 0.0006)
    return f"CH|{mesaj_id}|{dugum_id}|{kod}|{kisi}|{not_}|{enlem:.6f}|{boylam:.6f}"


# ---------------------------------------------------------------------------
# Meshtastic bağlantısı (kartlar gelince kullanılacak)
# ---------------------------------------------------------------------------

class MeshtasticBaglantisi:
    """USB ile bağlı merkez kartından gelen metin mesajlarını dinler."""

    def __init__(self, port: str | None):
        # Kütüphaneler yalnızca bu modda gerekir
        import meshtastic.serial_interface
        from pubsub import pub

        self.son_hata = None
        pub.subscribe(self._mesaj_geldi, "meshtastic.receive.text")
        self.arayuz = meshtastic.serial_interface.SerialInterface(devPath=port or None)

    def _mesaj_geldi(self, packet, interface):
        metin = packet.get("decoded", {}).get("text", "")
        # TEXTMSG modundaki düğümler metnin başına "<KısaAd>: " ekleyebilir
        if ": CH|" in metin:
            metin = metin.split(": ", 1)[1]
        mesaj = mesaj_coz(metin)
        if mesaj:
            mesaj_kaydet(mesaj)

    def onay_gonder(self, mesaj_id: str):
        self.arayuz.sendText(f"ONAY|{mesaj_id}")

    def kapat(self):
        self.arayuz.close()


@st.cache_resource
def meshtastic_baslat(port: str):
    return MeshtasticBaglantisi(port)


# ---------------------------------------------------------------------------
# Arayüz
# ---------------------------------------------------------------------------

def harita_ciz(df: pd.DataFrame):
    harita = folium.Map(location=MERKEZ_KONUM, zoom_start=15, control_scale=True)

    for dugum_id, bilgi in DUGUMLER.items():
        folium.Marker(
            bilgi["konum"],
            tooltip=f"{dugum_id}: {bilgi['ad']}",
            icon=folium.Icon(color="gray", icon="signal", prefix="fa"),
        ).add_to(harita)

    for _, satir in df.iterrows():
        aciklama, _, renk = DURUMLAR[satir["kod"]]
        soluk = satir["durum"] != "Yeni"
        folium.CircleMarker(
            (satir["enlem"], satir["boylam"]),
            radius=7 + 2 * min(satir["kisi"], 5),
            color=renk,
            fill=True,
            fill_opacity=0.25 if soluk else 0.7,
            tooltip=(
                f"{aciklama} | {satir['kisi']} kişi | {satir['dugum_id']}"
                f" | {satir['zaman'][11:]} | {satir['durum']}"
            ),
            popup=satir["not_"] or None,
        ).add_to(harita)

    st_folium(harita, height=480, use_container_width=True, returned_objects=[])


def main():
    st.set_page_config(page_title="CANHATTI Merkez Paneli", layout="wide")
    st.title("CANHATTI Koordinasyon Merkezi")

    # --- Kenar çubuğu ---
    with st.sidebar:
        st.header("Bağlantı")
        mod = st.radio("Çalışma modu", ["Simülasyon", "Meshtastic (USB)"])

        baglanti = None
        if mod == "Meshtastic (USB)":
            port = st.text_input(
                "Seri port (boş bırakılırsa otomatik bulunur)",
                placeholder="Windows: COM3, Linux: /dev/ttyUSB0",
            )
            try:
                baglanti = meshtastic_baslat(port)
                st.success("Merkez kartına bağlanıldı.")
            except Exception as hata:  # kart takılı değilse vb.
                st.error(f"Karta bağlanılamadı: {hata}")
        else:
            st.caption("Kart olmadan, rastgele mesajlarla deneme yapılır.")
            adet = st.number_input("Üretilecek mesaj sayısı", 1, 50, 5)
            if st.button("Mesaj üret", width="stretch"):
                for _ in range(adet):
                    mesaj_kaydet(mesaj_coz(rastgele_mesaj_metni()))
            otomatik = st.toggle("Her 10 saniyede bir mesaj üret")
            st.session_state["otomatik_uret"] = otomatik

        st.divider()
        if st.button("Tüm mesajları sil", width="stretch"):
            tumunu_sil()

        st.divider()
        st.caption("Durum kodları")
        for kod, (aciklama, oncelik, renk) in DURUMLAR.items():
            st.markdown(f":{renk}[●] **{kod}**: {aciklama} (öncelik {oncelik})")

    st.session_state["baglanti"] = baglanti
    canli_bolum()


@st.fragment(run_every=5)
def canli_bolum():
    """Her 5 saniyede bir yenilenen bölüm: özet, harita, liste."""
    if st.session_state.get("otomatik_uret"):
        son = st.session_state.get("son_uretim", 0)
        if time.time() - son > 10:
            mesaj_kaydet(mesaj_coz(rastgele_mesaj_metni()))
            st.session_state["son_uretim"] = time.time()

    df = mesajlari_getir()

    # --- Özet ---
    kolonlar = st.columns(len(DURUMLAR) + 1)
    yeni = df[df["durum"] == "Yeni"] if not df.empty else df
    kolonlar[0].metric("Bekleyen çağrı", len(yeni))
    for i, (kod, (aciklama, _, _)) in enumerate(DURUMLAR.items(), start=1):
        sayi = int((yeni["kod"] == kod).sum()) if not yeni.empty else 0
        kolonlar[i].metric(aciklama, sayi)

    if df.empty:
        st.info("Henüz mesaj yok. Simülasyon modunda soldan mesaj üretebilirsiniz.")
        return

    sol, sag = st.columns([3, 2])

    with sol:
        harita_ciz(df)

    with sag:
        st.subheader("Çağrılar (öncelik sırasıyla)")
        gosterim = df[["zaman", "durum_aciklama", "kisi", "dugum_id", "not_", "durum"]].rename(
            columns={
                "zaman": "Zaman",
                "durum_aciklama": "Durum",
                "kisi": "Kişi",
                "dugum_id": "Düğüm",
                "not_": "Not",
                "durum": "İşlem",
            }
        )
        st.dataframe(gosterim, hide_index=True, width="stretch", height=330)

        bekleyenler = df[df["durum"] == "Yeni"]
        if not bekleyenler.empty:
            secim = st.selectbox(
                "Çağrı seç",
                bekleyenler["mesaj_id"],
                format_func=lambda m: (
                    f"{m} - "
                    f"{bekleyenler.loc[bekleyenler['mesaj_id'] == m, 'durum_aciklama'].iloc[0]}, "
                    f"{bekleyenler.loc[bekleyenler['mesaj_id'] == m, 'dugum_id'].iloc[0]}"
                ),
            )
            b1, b2 = st.columns(2)
            if b1.button("Onay gönder", width="stretch"):
                baglanti = st.session_state.get("baglanti")
                if baglanti:
                    baglanti.onay_gonder(secim)
                durum_guncelle(secim, "Onaylandı")
                st.toast(f"{secim} numaralı çağrıya onay gönderildi.")
            if b2.button("Ekip yönlendirildi", width="stretch"):
                durum_guncelle(secim, "Ekip yönlendirildi")


if __name__ == "__main__":
    main()
