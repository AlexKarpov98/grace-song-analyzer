""""""
import os

AUDIO = ('.mp3', '.wav', '.m4a', '.flac', '.aif', '.aiff', '.ogg', '.aac')


def audio(name):
    return os.path.splitext(str(name))[1].lower() in AUDIO and not os.path.basename(str(name)).startswith('.')
