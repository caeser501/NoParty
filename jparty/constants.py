# NoParty constants

PORT = 8080
BUZZER_DELAY = 0.25  # in s
BEFORE_REVEAL_WAIT_TIME = 100  # in ms
CATEGORY_REVEAL_TIME = 2000  # in ms
QUESTION_REVEAL_TIME = 400  # in ms
FJTIME = 31
QUESTIONTIME = 4

#: length of the generated room code
ROOM_CODE_LENGTH = 8

#: how often the main thread drains buzzer events from the tornado thread
EVENT_POLL_MS = 30
