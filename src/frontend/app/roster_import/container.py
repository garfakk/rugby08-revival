"""
app/roster_import/container.py — the two roster files, byte for byte
======================================================================
Both files hold the same database; only the order of the sections differs.

  .rdf (0x3583C bytes, the game's raw roster; md5 name 73cb47…rdf)
      0x00000  u32 header (0x0D00)
      0x00004  2000 player records of 0x64 bytes
      0x30D44  "team table", 0x3A18 bytes: its first 0x64 bytes are read
               as a 2001st player slot (created player), then 142 team
               blocks of 0x68 bytes from 0x30DA8
      0x3475C  GameFace table (90 created faces x 0x30), 0x10E0 bytes

  .ros (a roster saved by the game, <Documents>/EA SPORTS(TM) Rugby 08/
        <Name>.ros/<Name>.ros): shared/ea_memcard header + a 0x35838-byte
        payload = [team table][2000 players][GameFace table]
        (no rdf header).

Rosters edited by hand keep the old payload CRC and the game still loads
them, so a payload CRC mismatch is not an error here.
"""
import os

from shared import ea_memcard

RDF_SIZE = 0x3583C
RDF_HEADER = b"\x00\x0d\x00\x00"
PLAYER_SIZE = 0x64
PLAYER_SLOTS = 2000                  # records 0..1999; record 2000 = team table head
PLAYERS_OFF = 0x04
TABLE_OFF = 0x30D44
TABLE_SIZE = 0x3A18
TEAMS_OFF = 0x30DA8
TEAM_SIZE = 0x68
TEAM_COUNT = 142
GAMEFACE_OFF = 0x3475C
GAMEFACE_SIZE = 0x10E0
ROS_PAYLOAD = TABLE_SIZE + PLAYER_SLOTS * PLAYER_SIZE + GAMEFACE_SIZE     # 0x35838
ROS_SIZE = ea_memcard.HEADER + ROS_PAYLOAD


class RosterError(Exception):
    pass


def player_offset(index):
    """rdf offset of player record `index` (0..2000; 2000 = the slot in the
    team table head)."""
    return PLAYERS_OFF + index * PLAYER_SIZE


def team_offset(index):
    """rdf offset of team block `index` (0..141; game team id = index + 1)."""
    return TEAMS_OFF + index * TEAM_SIZE


def ros_payload_to_rdf(payload, header=RDF_HEADER):
    players = payload[TABLE_SIZE:TABLE_SIZE + PLAYER_SLOTS * PLAYER_SIZE]
    table = payload[:TABLE_SIZE]
    faces = payload[TABLE_SIZE + PLAYER_SLOTS * PLAYER_SIZE:]
    return bytearray(header + players + table + faces)


def rdf_to_ros_payload(rdf):
    return (bytes(rdf[TABLE_OFF:TABLE_OFF + TABLE_SIZE])
            + bytes(rdf[PLAYERS_OFF:TABLE_OFF])
            + bytes(rdf[GAMEFACE_OFF:GAMEFACE_OFF + GAMEFACE_SIZE]))


def to_ros(rdf):
    """rdf image -> complete .ros file bytes."""
    if len(rdf) != RDF_SIZE:
        raise RosterError(f"roster image has {len(rdf)} bytes, expected {RDF_SIZE}")
    return ea_memcard.pack(rdf_to_ros_payload(rdf))


def parse(data, name="roster"):
    """File bytes -> (rdf image as bytearray, "ros" | "rdf")."""
    if data[:4] == b"20CM":
        payload = ea_memcard.unpack(data, size=ROS_PAYLOAD, check_payload=False)
        if payload is None:
            raise RosterError(f"{name} is not a Rugby 08 roster")
        return ros_payload_to_rdf(payload), "ros"
    if len(data) != RDF_SIZE:
        raise RosterError(f"{name} is not a Rugby 08 roster ({len(data)} bytes)")
    return bytearray(data), "rdf"


def load(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as e:
        raise RosterError(str(e)) from e
    return parse(data, os.path.basename(path))


def write(path, rdf):
    """Write the image as .ros or .rdf, by the file's extension."""
    data = to_ros(rdf) if path.lower().endswith(".ros") else bytes(rdf)
    if len(data) not in (RDF_SIZE, ROS_SIZE):
        raise RosterError("roster image has the wrong size")
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return path
