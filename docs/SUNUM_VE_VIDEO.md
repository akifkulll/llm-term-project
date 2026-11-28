# Sunum ve 2 Dakikalık Video Planı

## Video (yalnızca ilk 2:00 izlenir)

| Süre | İçerik | Ekranda |
|---|---|---|
| 0:00–0:15 | Problem: "İşletme sahipleri SQL bilmeden verilerine Türkçe soru soramıyor." | Başlık slaytı (TurkishQL · SQLinguistics) |
| 0:15–0:30 | Literatür (Spider, BIRD, DIN-SQL, DAIL-SQL) ve alternatifler (zero-shot, few-shot, çeviri+few-shot) | Alternatifler tablosu |
| 0:30–0:50 | Mimari: linking → prompt → LLM → doğrulama → read-only çalıştırma → otomatik düzeltme → grafik | `docs/ARCHITECTURE.md` diyagramı |
| 0:50–1:40 | **Canlı demo, yeni soru yazarak:** (1) "Geçen ay şubelere göre ciro" → SQL + tablo + çubuk grafik; (2) zor durum: "nilufer subesinde gecen ay en cok satilan 3 urun" (Türkçe karakter yok) → Pipeline adımları panelinde değer eşleşmesi ve gerekirse düzeltme denemesi; (3) "Yöntem karşılaştırma" sekmesinde aynı soru: TurkishQL vs few-shot | Streamlit |
| 1:40–2:00 | Kazanç/değer: execution accuracy farkı, soru başına süre ve maliyet (ölçtüğünüz sayılar) | Değerlendirme sekmesi |

## Sunum slaytları (hepsi zorunlu)

Taslak hazır: `docs/slides/TurkishQL_Presentation.pdf` (kaynak `docs/slides/slides.html`). Sayılar değerlendirme
çıktısından okunur. Kendi değerlendirmenizi çalıştırdıktan sonra `docs/team.csv` dosyasını doldurun
(Excel'deki ile aynı) ve şunu çalıştırın:

    python scripts/export_docs.py --price-in <USD/1M> --price-out <USD/1M>

Grup No için: `GROUP_NO="Grup 7" python scripts/export_docs.py` (PowerShell: `$env:GROUP_NO="Grup 7"`).
Gerekiyorsa metni `scripts/export_docs.py` içinde düzenleyin; PDF'i her seferinde yeniden üretin.

1. Başlık, takım, roller özeti
2. Problem ve hedef kullanıcı
3. Literatür (≥5 kaynak, her biri 1 satır)
4. Alternatif yöntemler + ölçüm tablosu
5. Teknik mimari (diyagram + modeller: ad, sağlayıcı, precision, nerede çalışıyor)
6. Canlı demo (uygulamayı aç, yeni soru yaz)
7. Sonuçlar: zorluk ve kategoriye göre doğruluk, ablation, başarısız örnek
8. Kazanç ve değer (hesaplamalarıyla)
9. Takım ve roller
10. **AI Usage slaytı** (raporun 9. bölümündeki tablonun özeti)

## Demo öncesi kontrol listesi

- [ ] `.env` ayarlı, `ollama list` modelde `qwen2.5-coder:7b` var (veya API key geçerli)
- [ ] `python -m pytest -q` geçiyor
- [ ] `streamlit run app.py` açılıyor; ilk soruyu demo öncesi bir kez çalıştırın (model belleğe yüklensin)
- [ ] Değerlendirme en az bir kez tam çalıştırıldı ve "Değerlendirme" sekmesinde görünüyor
- [ ] İnternet kesilirse: yerel Ollama modeli internetsiz çalışır
