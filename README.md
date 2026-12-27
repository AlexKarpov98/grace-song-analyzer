# Аналізатор пісень

Програма, яка готує пісню для гурту прославлення. Зі звуку вона визначає:

- **доріжки**: вокал, барабани, бас, гітара, клавішні, клік;
- **частини**: коли починається кожен куплет, приспів, брідж і повтор;
- **акорди**: зміну кожного акорду посекундно й місце над складом у тексті;
- **слова**: час кожного рядка і слова;
- **тональність** доріжок і їхній збіг у часі.

## Як це працює

Застосунок запускає GitHub Actions для однієї пісні й передає тимчасовий квиток. Скрипти беруть за ним пісню та звук, аналізують і повертають результат застосунку. Квиток діє 8 годин і лише для цієї пісні.

У репозиторії немає ключів, пісень, записів чи даних людей. Звук завантажується на час аналізу й зникає разом із сервером. Журнали не містять тексту пісень.

| Файл | Що робить |
|---|---|
| `.github/workflows/song-service.yml` | розмітка пісні за доріжками й записом, звірка акордів |
| `.github/workflows/song-analyze.yml` | аналіз нової пісні з файлу |
| `.github/workflows/track-keys.yml` | тональність доріжок і збіг у часі |
| `scripts/song-analyze/` | аналіз звуку (Python) і зіставлення з текстом (Node) |
| `scripts/song-analyze/chordfit/` | час акордів і місце над складом |

## Запуск на своєму комп'ютері

Потрібні Python 3.12, Node 24 і ffmpeg.

```bash
pip install -r scripts/song-analyze/requirements.txt
```

```bash
python scripts/song-analyze/run.py пісня.mp3 --text текст.txt --out результат
```

## Чужий код і моделі

- [BTC-ISMIR19](https://github.com/jayg996/BTC-ISMIR19), розпізнавання акордів, ліцензія MIT (`scripts/song-analyze/btc/LICENSE`).
- BS-RoFormer через [audio-separator](https://github.com/nomadkaraoke/python-audio-separator), [Demucs](https://github.com/adefossez/demucs), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [beat_this](https://github.com/CPJKU/beat_this), torchaudio MMS. Моделі завантажуються під час запуску.

Код збирається автоматично з основного проєкту, тому зміни тут буде перезаписано.
