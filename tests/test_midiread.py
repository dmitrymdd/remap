"""Чтение MIDI (core/midiread.py) и границы формата при записи: файлы собраны из байтов, результат проверяется своим
разбором байтов, а не через mido (mido одинаково ошибся бы и при чтении входа, и при проверке результата)."""
import struct

import mido
import pytest

from remap.core import RemapProfile, Rule, convert, convert_batch
from remap.core.convert import DELTA_TOO_LONG, MAX_DELTA
from remap.core.midiread import NO_TRACKS, SPLIT_SYSEX, ZERO_DIVISION, UnsupportedMidiError, read_midi


def varlen(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append(0x80 | (n & 0x7F))
        n >>= 7
    return bytes(reversed(out))


def smf(*tracks: bytes, fmt: int = 1, division: int = 480, count: int | None = None) -> bytes:
    """Стандартный MIDI-файл из готовых байтов дорожек (события с delta time)."""
    n = len(tracks) if count is None else count
    head = b"MThd" + struct.pack(">LHHh", 6, fmt, n, division)
    return head + b"".join(b"MTrk" + struct.pack(">L", len(t)) + t for t in tracks)


def abs_events(data: bytes) -> list[tuple[int, bytes]]:
    """(абсолютное время, байты события без delta) первой дорожки — свой разбор, без mido и без running status."""
    pos = 14
    assert data[pos:pos + 4] == b"MTrk"
    end = pos + 8 + struct.unpack(">L", data[pos + 4:pos + 8])[0]
    pos += 8
    now, out = 0, []
    while pos < end:
        delta = 0
        while True:
            b = data[pos]
            pos += 1
            delta = (delta << 7) | (b & 0x7F)
            if b < 0x80:
                break
        now += delta
        status = data[pos]
        if status in (0xFF, 0xF0, 0xF7):
            start = pos
            pos += 2 if status == 0xFF else 1
            length = data[pos]  # в тестах длины < 128
            pos += 1 + length
        else:
            start = pos
            pos += 2 if status & 0xF0 in (0xC0, 0xD0) else 3
        out.append((now, data[start:pos]))
    return out


EOT = b"\x00\xff\x2f\x00"


def write(tmp_path, data: bytes):
    src = tmp_path / "in.mid"
    src.write_bytes(data)
    return src


def keep_all():
    return RemapProfile("empty")


def test_unknown_meta_keeps_its_delta_time(tmp_path):
    # FF 70 — неизвестное метасобытие на тике 10: mido прочитал бы его с time=0 и сдвинул бы всё дальше на 10 тиков
    track = b"\x0a\xff\x70\x00" + b"\x05\x90\x24\x64" + b"\x0a\x80\x24\x40" + EOT
    src = write(tmp_path, smf(track))
    assert [m.time for m in read_midi(src).tracks[0]] == [10, 5, 10, 0]
    convert(src, tmp_path / "out.mid", keep_all())
    times = [t for t, _ in abs_events((tmp_path / "out.mid").read_bytes())]
    assert times == [10, 15, 25, 25]


def test_unknown_meta_time_survives_note_deletion(tmp_path):
    track = b"\x00\x90\x26\x64" + b"\x0a\xff\x70\x01\x07" + b"\x05\x80\x26\x40" + b"\x05\x90\x24\x64" + EOT
    src = write(tmp_path, smf(track))
    convert(src, tmp_path / "out.mid", RemapProfile("del", rules={38: Rule.delete()}))
    events = abs_events((tmp_path / "out.mid").read_bytes())
    assert [(t, e[:2]) for t, e in events] == [(10, b"\xff\x70"), (20, b"\x90\x24"), (20, b"\xff\x2f")]


def test_whole_sysex_is_kept_byte_for_byte(tmp_path):
    track = b"\x00\xf0\x03\x7d\x01\xf7" + b"\x0a\x90\x24\x64" + EOT
    src = write(tmp_path, smf(track))
    convert(src, tmp_path / "out.mid", keep_all())
    assert abs_events((tmp_path / "out.mid").read_bytes())[0] == (0, b"\xf0\x03\x7d\x01\xf7")


@pytest.mark.parametrize("track", [
    b"\x00\xf0\x02\x7d\x01" + b"\x0a\xf7\x02\x02\xf7" + EOT,  # SysEx из двух частей: F0 без F7 и продолжение F7
    b"\x00\xf7\x02\x01\x02" + EOT,                             # «escape»-событие F7
], ids=["split", "escape"])
def test_split_sysex_is_refused_not_rewritten(tmp_path, track):
    src = write(tmp_path, smf(track))
    with pytest.raises(UnsupportedMidiError, match="split into parts"):
        convert(src, tmp_path / "out.mid", keep_all())
    assert not (tmp_path / "out.mid").exists()
    result = convert_batch([src], keep_all())
    assert result.files[0].error == SPLIT_SYSEX


@pytest.mark.parametrize("data, message", [
    (smf(count=0), NO_TRACKS),
    (smf(fmt=2, count=0), NO_TRACKS),
    (smf(b"\x00\x90\x24\x64" + EOT, division=0), ZERO_DIVISION),
], ids=["type1-no-tracks", "type2-no-tracks", "zero-division"])
def test_damaged_headers_are_errors(tmp_path, data, message):
    src = write(tmp_path, data)
    with pytest.raises(UnsupportedMidiError) as e:
        read_midi(src)
    assert str(e.value) == message
    assert convert_batch([src], keep_all()).files[0].error == message


def test_smpte_division_is_kept(tmp_path):
    division = struct.unpack(">h", bytes([0xE7, 0x28]))[0]  # −25 кадров/с, 40 тиков на кадр
    src = write(tmp_path, smf(b"\x00\x90\x24\x64" + b"\x0a\x80\x24\x40" + EOT, division=division))
    convert(src, tmp_path / "out.mid", keep_all())
    assert (tmp_path / "out.mid").read_bytes()[12:14] == b"\xe7\x28"


def test_running_status_is_followed(tmp_path):
    # note_on 36, затем note_on 38 без байта статуса; неизвестное метасобытие после них — на своём тике
    track = b"\x00\x90\x24\x64" + b"\x05\x26\x64" + b"\x07\xff\x70\x00" + EOT
    src = write(tmp_path, smf(track))
    assert [m.time for m in read_midi(src).tracks[0]] == [0, 5, 7, 0]


def test_too_long_pause_after_deletion_is_an_error(tmp_path):
    # удалённые ноты отдают своё время следующему событию: MAX_DELTA + 10 в 4 байта переменной длины не влезает
    track = varlen(MAX_DELTA) + b"\x90\x26\x64" + b"\x0a\x80\x26\x40" + EOT
    src = write(tmp_path, smf(track))
    with pytest.raises(UnsupportedMidiError, match="longer than a MIDI file allows"):
        convert(src, tmp_path / "out.mid", RemapProfile("del", rules={38: Rule.delete()}))
    assert convert_batch([src], RemapProfile("del", rules={38: Rule.delete()})).files[0].error == DELTA_TOO_LONG


def test_longest_pause_still_fits(tmp_path):
    track = varlen(MAX_DELTA - 10) + b"\x90\x26\x64" + b"\x0a\x80\x26\x40" + EOT
    src = write(tmp_path, smf(track))
    convert(src, tmp_path / "out.mid", RemapProfile("del", rules={38: Rule.delete()}))
    assert mido.MidiFile(str(tmp_path / "out.mid")).tracks[0][-1].time == MAX_DELTA
