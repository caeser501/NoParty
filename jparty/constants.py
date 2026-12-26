# NoParty constants

PORT = 8080

#: length of the generated room code
ROOM_CODE_LENGTH = 4

#: how often the main thread drains buzzer events from the tornado thread
EVENT_POLL_MS = 30

#: how long a disconnected player stays visible as offline before dropping
DEVICE_OFFLINE_GRACE_SEC = 60.0
