# NoParty - manual verification checklist

Tick each box as you run it on the real host machine. Every item states the
expected result; note the actual result if it differs. Suggested kit: the
host laptop, a second display, at least two phones per team (one to act as
captain), and a test session containing one question of every type plus a
boost question and a Final Question (`sessions/sample` covers text,
image, pixel_image, zoom_image, audio and boosts, but not video,
audio_video_reveal, image_video_reveal or spotify).

## 0. Before you start

- [ ] Validator passes on the test session (`python -m jparty.session <folder>`). - Expected: one `OK` line (teams, boards × 5×5, 1 final question), exit 0.
- [ ] Host speakers/headphones are connected and selected as the output device. - Expected: audio questions and tones are audible on the host machine.
- [ ] Phones are on the same LAN as the host and can reach the host on port 8080 (firewall allows it). - Expected: no phone/browser connection errors when joining.
- [ ] `crash_dump.log` location is known and the folder is writable. - Expected: a crash (if any) leaves a log instead of vanishing silently.

## 1. Startup and displays

### Two-display mode (host laptop + second display)

- [ ] Launch with two monitors attached and no flags. - Expected: host window maximised on the primary screen; player display fullscreen on the second screen showing the welcome/lobby screen; host panel and session setup visible on the host.
- [ ] Launch with only one monitor and no flags. - Expected: "Second monitor not found" dialog explaining `--single-screen`, app exits with code 1.
- [ ] Launch with no audio output device (or unplug speakers). - Expected: "Audio error" dialog, app exits; relaunching with `--no-audio-check` starts anyway.
- [ ] Launch while another program holds port 8080 (or with `--port` set to a busy/invalid port). - Expected: port-error dialog suggesting `--port`, app exits cleanly.
- [ ] Close the host window. - Expected: app quits, buzzer server stops, display window closes with it.

### Single-screen mode

- [ ] Launch with `--single-screen` on a one-monitor machine. - Expected: no "second monitor" dialog; player display opens as a normal resizable 1280×800 window (not fullscreen) and the host window opens maximised and raised in front.
- [ ] Move/resize the display window and alt-tab between the two windows. - Expected: both windows stay usable, content (board/question) follows the game state in each.
- [ ] In single-screen mode, play one full question end-to-end (open, read, buzz, judge, close). - Expected: display and host windows stay in sync at every step, exactly as in two-display mode.

## 2. Buzzer phones - LAN join

- [ ] Lock the phone while the buzzer page is open (HTTPS/Pangolin) - Expected: the page requests a screen wake lock so the screen stays awake where supported; if the phone still locks or drops the socket, unlocking auto-reconnects the same device (and re-binds mid-game) without re-entering details.
- [ ] Join flow - Expected: typing the room code auto-loads the team list (even before entering a name); fill in a name, pick a team and press Join once. The list refreshes when the tab regains focus (e.g. host added a team).
- [ ] On the player display lobby, read the room code, QR code, join URL and team cards. - Expected: room code matches the host panel header; QR encodes the shown join URL; session name and compact score-card-style team boxes are shown (same height/strip as the board scoreboard) with each connected player's name listed horizontally inside their team; there is no "Scan to join" text or oversized empty box.
- [ ] Scan the QR (or type the URL) on a phone. - Expected: buzzer page loads inside a few seconds with the room code pre-filled (`/?room=ABCD`).
- [ ] Submit a wrong room code. - Expected: an error is shown (`bad_room`); no team list is presented.
- [ ] Enter the correct room code, a display name and a team, then join. - Expected: "joined" state on the phone (name + team shown); the device appears in the host panel under that team with a green online dot (●).
- [ ] Join a second phone to the same team and more phones to another team. - Expected: all devices listed under their teams; "No phones connected." placeholders replaced.
- [ ] Reload the buzzer page on a joined phone. - Expected: the same device is recognised (long-lived `noparty_token` cookie), no duplicate device appears in the panel.
- [ ] Re-join the same phone choosing a different team/name. - Expected: the existing device is re-bound to the new name/team, the old socket is dropped, panel updates in place.
- [ ] Join with an empty name or a bogus team. - Expected: a validation error on the phone; no device is created.

## 3. Buzzer phones - Pangolin public URL

- [ ] Start the app with `--public-url https://<your-pangolin-host>` with the Pangolin tunnel running. - Expected: no startup error; tunnel routes the public HTTPS host to the local buzzer server (port 8080).
- [ ] Check the player-display lobby screen. - Expected: QR code and primary URL are the public URL; the local LAN address is shown underneath as "Local fallback".
- [ ] From a phone **off** the LAN (mobile data or a different Wi-Fi), open the public URL / scan the QR. - Expected: buzzer page loads over HTTPS/WSS, room code pre-filled, joining works identically to LAN.
- [ ] Buzz, and trigger a captain prompt (boost or Final Question), from the off-LAN phone. - Expected: buzz result and prompt arrive on the phone; host panel responds as with a LAN phone.
- [ ] Stop the tunnel and join from off-LAN. - Expected: join fails for the remote phone only; a LAN phone using the fallback URL still joins and plays.

## 4. Session loading and board selection

- [ ] Start with no `--session` and no `session` in `config.json`. - Expected: a valid session (`sessions/sample` preferred, else first valid under `sessions/`) is auto-loaded; host lobby shows its summary and team names; display shows the session name.
- [ ] Pick another session from the host lobby dropdown. - Expected: summary updates (name, team/board/question counts), board list rebuilds, display lobby updates to the new session/teams.
- [ ] Use "Open folder…" to browse to a session folder outside `sessions/`. - Expected: it loads and appears selected in the dropdown.
- [ ] Browse to an invalid folder (missing/bad `session.json`, non-5×5 board, escaping media path). - Expected: warning dialog listing the validator errors; previously loaded session stays active.
- [ ] Launch with `--session <invalid folder>`. - Expected: "Invalid session" dialog at startup and the app exits (no lobby).
- [ ] Add a new session folder under `sessions/` and press Refresh. - Expected: the new session appears in the dropdown without restarting.
- [ ] Hover a board row in the lobby board list. - Expected: tooltip shows the computed question values for that board's multiplier (e.g. ×1.5 → 150/300/450/600/750).
- [ ] Untick a board, reorder boards with ▲/▼ (buttons disable at the ends). - Expected: unticked boards are excluded; order shown is the play order; Start stays enabled while ≥1 board is ticked.
- [ ] Untick **all** boards. - Expected: "Start game" becomes disabled.
- [ ] In onboarding or board view (no question open), press "Show join QR" on the host panel. - Expected: player display switches to the lobby join screen with room code + QR; button becomes "Hide join QR"; hiding it returns to the current onboarding slide or board; clicking a board question hides the QR and opens the question; the button is disabled while a question is open or a buzzer test is active (in the lobby the player display already shows the QR).
- [ ] Start the game with a reordered, partially skipped selection. - Expected: host switches to the board page with header "<session name>  Board 1/N: <name>"; display shows the first selected board; skipped boards never appear; phones receive `game_started` and buzzers activate.
- [ ] Start the game in board view. - Expected: host switches to the first selected board; the player display enters onboarding with the Start page (large title + compact team strip), then **Next** steps through How to play (mini board illustration), Buzzer test (stage columns with chunky player pills), Ready, and finally board 1. The host panel has Previous/Next buttons and a stage dropdown for onboarding pages, boards and Final Question.
- [ ] On Board 1 before opening any question, press **Previous**. - Expected: display returns to onboarding (Ready first, then earlier pages), and **Next** from Ready returns to Board 1. After opening any question, Previous from Board 1 no longer enters onboarding; use Reset to lobby to replay it.
- [ ] On the Buzzer test page, have every connected phone buzz repeatedly. - Expected: each accepted buzz lights that player's pill and team card, plays the buzzer cue every time, and never locks anyone out; moving away from the page closes test buzzers. During onboarding, each team card in the host panel shows that team's total test buzz text (e.g. "2 buzzes", tooltip "Buzzer test buzzes: 2"); counts keep accumulating across onboarding pages, reset for a new onboarding run, and mid-game Test buzzers do not change them.
- [ ] During board play (no question open), press **Test buzzers** in the host panel. - Expected: display switches to the Buzzer test page (hiding any join QR), phones can buzz repeatedly with lights/sound, stage navigation, host board clicks, board-advance banner and Settings are temporarily locked, and **Stop test** returns to the same board with scores/questions preserved. Button disabled while a question is open.
- [ ] Play to the end of a board (last question closed). - Expected: the board does **not** auto-advance; host board shows a banner "Board complete" with a **Next board** button (final board: **Start Final Question**), and the host decides when to continue. New boards build up their tiles in a diagonal wave from top-left to bottom-right.
- [ ] Click **Next board** in that banner (or **Start Final Question** on the last board). - Expected: next selected board loads; on the last board Final Question submissions open immediately from the same button. The fixed stage bar's **Next stage**/dropdown can also jump ahead directly (ending the current board's remaining questions unplayed).
- [ ] While the board-complete banner is showing, try to pick a question from the next board (or programmatically select a question): Expected: rejected with a note to advance first; nothing is consumed, and no banner is clickable while a question is open.

## 5. Question types (one question of each, on the player display)

- [ ] Bilingual questions - Expected: each question and answer shows English when the host/display selectors are English; selecting Deutsch shows the German text for questions that have it and falls back to English otherwise. Host and display languages switch independently and live, including after answer reveal, media captions, and Final Question. Selections survive Reset to lobby and new games within the app session, and reset to English on restart.
- [ ] Edit a bilingual question or Final Question - Expected: question editor has English and Deutsch tabs; saving both languages roundtrips, blank German is omitted, and filling only one German field is rejected.
- [ ] `text` - Expected: question text shows on the display; answer visible only in the host panel until judged/closed.
- [ ] `image` - Expected: the picture is shown alongside the question for the whole question; after reveal it stays visible with the answer as a compact caption beneath it.
- [ ] `image_video_reveal` - Expected: the image is shown during the question; the answer video appears and plays only when the answer resolves (correct or **Show answer**), never on a wrong answer. The answer text stays visible as a compact caption under the video, and Pause/Replay/Stop become available once the video is revealed.
- [ ] `pixel_image` - Expected: legacy questions resolve linearly from `pixel_size` to clear over `duration` seconds; keyframed questions follow their block-size keyframes with each keyframe's chosen easing (ease by default, or linear) over `duration` seconds. Block sizes are in source-image pixels, so editor preview, fullscreen preview, and the player display show the same mosaic.
- [ ] `zoom_image` - Expected: legacy questions zoom linearly from `start_zoom` to `end_zoom` over `duration` seconds; keyframed questions follow their zoom/focus keyframes with each keyframe's chosen easing (ease by default, or linear) over `duration` seconds.
- [ ] On a `pixel_image` or `zoom_image` question, use the effect-speed button in the host panel and clicked tile media controls. - Expected: the icon-only button shows one, two, or three play triangles for 1x, 2x, or 3x and cycles through them on each click; speed changes affect the running reveal immediately, Replay keeps the selected speed, and opening another question resets it to 1x. The button is hidden for all other question types.
- [ ] Edit a `pixel_image` or `zoom_image` question in the session editor. - Expected: the resizable preview sidebar opens with a draggable divider, a play/pause button, a scrubbable timeline, and a fullscreen preview button; the preview grows when the sidebar or window grows. `pixel_image` shows pixel-size keyframes (inspector labels Pixel size); `zoom_image` shows zoom/focus keyframes plus a focus map with the keyframe path. Both have selectable/draggable timeline markers and a playback playhead; the inspector shows the selected keyframe's time in seconds, value, and easing. Selecting a keyframe jumps the preview to its time; clicking/dragging empty timeline space scrubs; double-clicking empty space adds a keyframe; keyboard selection, nudging and Delete work with visible focus outlines and accessible control names.
- [ ] Image/video preview and fullscreen. - Expected: any image, video, or reveal question shows the media preview pane with play/pause and a scrubbable timeline (videos seek when scrubbed). The fullscreen button opens an in-game preview with the media at its final 16:9 player-display size, play/pause, a scrubbable timeline, Esc to exit, and an Exit fullscreen button beside the media controls. The question header keeps the category on the left and the value pinned to the right edge.
- [ ] `video` - Expected: clip plays on the display with the question (sound via host speakers).
- [ ] `audio` - Expected: clip plays while the question is live; with a deliberately missing audio file the session still loads (warning only) and the question runs silently without blocking the game.
- [ ] `audio_video_reveal` - Expected: one video file is selected in the editor. During the question its audio plays with the picture hidden; the video is revealed only when the answer resolves (judged/closed path), not before, with the answer caption beneath it.
- [ ] `spotify` - Expected: select the question, then press **Spotify** in the host panel - it opens the track in the Spotify desktop app (falls back to the web link if the handler is missing). If the URL has a `?t=` timestamp, Spotify should seek to that position once the track becomes active (best-effort via Windows media controls; otherwise playback starts at 0:00). The game flow is not blocked.
- [ ] Non-audio media file missing from a session. - Expected: session load fails with the validator error naming the missing file (contrast with the audio case above).

## 6. Buzzing, wrong answers and pause-on-buzz

- [ ] Open a normal question from the host board. - Expected: display switches to the question stage with the question text/media visible immediately; host panel shows category, value, type, question and answer. Text questions show **Question read** (also Spacebar); media/effect/image/Spotify questions hide it because their buzz works immediately. Correct/Wrong start disabled; scoreboard visible on both windows. Boost questions hide the read button because **Reveal question** controls them instead. The main question/media card fills the space between the header and the team cards: the gap below the card is no bigger than the gap above it, and media (including media answers with captions) uses the extra height.
- [ ] Judge Correct or Wrong on the player display. - Expected: a compact colored Correct/Wrong badge appears at the top-right corner inside the question card; the card and team cards do not resize or shift, and the badge does not cover the media answer caption.
- [ ] On an unread text question, buzz from a phone before pressing **Question read** / Spacebar. - Expected: the buzzer sound plays immediately, the question text hides leaving the card empty (the BUZZED IN sticker remains in fusion), the buzz claims the floor and closes buzzers, and the host panel enables **Correct** and **Wrong** right away. **Question read** stays available (and Space works) to reveal the text manually if desired.
- [ ] Judge that early buzz **Correct**. - Expected: the score increases; the answer stays hidden; the question text reappears on the player display so the host can finish reading it; the Question read button hides; **Show answer** remains enabled. Pressing **Show answer** then reveals the answer as usual.
- [ ] Judge an early buzz **Wrong**. - Expected: the score decreases; the answer stays hidden; the question text reappears so the host can finish reading; remaining teams' buzzers reopen. Another early buzz before reading confirmation hides the text again and is judged the same way.
- [ ] On a media, effect, image or Spotify question, buzz immediately after opening it. - Expected: **no read confirmation is needed** and there is no Question read button. The buzz immediately claims the floor and closes buzzers; media/effects pause and stay visible until Resume or judging.
- [ ] On a text question, press **Question read** or Spacebar with no buzz. - Expected: the Question read button disappears once confirmed; the next buzz gets the floor normally. Space only confirms text questions, and only when the host window is focused and you are not typing in a text field/control. Space never clicks a focused host button; press **Enter** to activate a focused host button instead.
- [ ] Accidental buzz on a live question. - Expected: **Reset buzz** appears in the contextual row while the buzz is active. Clicking it releases the buzz with no score change or lockout, clears any early-buzz state, resumes media only if that buzz paused it, reopens eligible buzzers, and hides Reset buzz again. It is not offered for an active boost floor.
- [ ] Press "Open buzzers", then buzz with two phones on different teams almost together after the reading is confirmed. - Expected: button flips to "Close buzzers"; first phone wins (accepted, team/device named in the host panel), the other is rejected `too_late`; a second phone on the winning team is also rejected while the floor is held.
- [ ] Close buzzers, then buzz. - Expected: buzz rejected with reason `closed` on the phone; no winner is recorded.
- [ ] Try to open buzzers with no question live, after answering, or after a winner. - Expected: moderator note explains buzzers can only open while a question waits for a buzz; state unchanged.
- [ ] Buzz during a playing video/audio clip (and during pixel/zoom effects). - Expected: all question media/effects pause at the buzz moment immediately (pause-on-buzz); progress does not advance while the answer is judged.
- [ ] Judge ✓ Correct. - Expected: winning team gains the question value on host and display scoreboards; the answer is revealed on the display (media stays visible with the answer caption beneath it, and an `audio_video_reveal` or `image_video_reveal` video plays); winning team's phones get positive feedback; question status says to close the question.
- [ ] Judge ✗ Wrong. - Expected: buzzing team loses the question value; the answer is **not** revealed on the display or sent to phones; that team is locked out and the buzzers reopen for the other teams so they can still buzz. Once all teams have answered wrong (or on a boost question) the buzzers close and the question stays open.
- [ ] After a wrong answer, try buzzing from the same team, then from another team. - Expected: same team ignored/locked; another team's buzz wins the floor; judging correctly then reveals the answer.
- [ ] Press "Show answer" on the host panel while a question is open. - Expected: the answer appears on the player display (media answers keep the media and add the answer caption beneath it; an unrevealed `audio_video_reveal` or `image_video_reveal` video plays); "Show answer" then disables.
- [ ] "Close question" (with and without judging). - Expected: returns to the board on both windows; the question tile is spent/marked played; no score change when closed unjudged.
- [ ] Open a question, then use the media Pause/Resume while it is buzz-paused. - Expected: pause state flips cleanly and playback resumes from where it stopped (see also §10).

## 7. Boosts (hidden question + host reveal)

- [ ] Open a `boost: true` question. - Expected: the boost cue plays immediately when the question opens; host meta shows Boost; boost row (team dropdown + Assign / Reveal question / Cancel) visible under the question text; the player display hides the question text/media and shows a plain `BOOST` card face (which stays unchanged through team assignment and wagering); the clicked question tile on the host board shows no shared buttons (only media controls once a media boost is revealed).
- [ ] Assign the boost to a team that has a captain online. - Expected: only that team's captain phone receives the wager prompt (0–1000); other phones and non-captain phones on that team get nothing; moderator shows "waiting for wager".
- [ ] Try to open buzzers before the wager / on any boost question. - Expected: blocked with an explanation note (boosts don't use buzzers).
- [ ] Submit wagers of 0 and 1000 from the captain; also try −1 and 1001. - Expected: 0 and 1000 are accepted (`wager_accepted`, moderator shows the wager); out-of-range values are rejected/not accepted.
- [ ] Have a non-captain attempt a wager (e.g. stale/replayed prompt). - Expected: rejected (`not_captain`); game state unchanged.
- [ ] After the wager is accepted, check the display and the host panel. - Expected: the question is **still hidden**; the **Reveal question** button in the boost row under the question text becomes enabled; judging buttons stay disabled until the host clicks it. No extra buzz is required - the assigned team already has the floor.
- [ ] Click **Reveal question** in the host panel. - Expected: the boost question (text/media) appears on the player display (boost media resumes; media boost questions now show their tile media controls), the Reveal question button hides, and Correct/Wrong become enabled. The moderator status also updates.
- [ ] Judge the boost correctly, then wrongly (two boost questions). - Expected: score changes by the **wager**, not the question value, in both cases; correct reveals the answer; wrong keeps the answer hidden and ends the boost; use Show answer/Close question to finish.
- [ ] Cancel boost before the wager (after assigning). - Expected: assignment cleared, captain's open prompt is closed (`prompt_closed`), question becomes a normal visible question that any team can buzz on after **Question read** / Spacebar confirms the reading. Cancel is unavailable once the wager gave the team the floor.
- [ ] Assign a boost to a team with no captain online. - Expected: moderator stays in "waiting for wager" with no prompt delivered anywhere and no crash; appointing a captain in the panel (§9) unblocks it (re-assign if needed).
- [ ] Question controls split - Expected: the clicked question tile only shows media-specific controls: Play/Pause and Replay for media questions, the one/two/three-triangle speed toggle as well for `pixel_image`/`zoom_image`, or Play/Pause and the Spotify button for Spotify questions (text questions and hidden boosts show none); Correct/Wrong, Show answer, Close, Reveal question and boost controls (Assign / Reveal question / Cancel) live in the host panel under the question text; buttons appear/disappear contextually without clipping.

## 8. Final Question - review, winner and tie

- [ ] Finish/skip the last board. - Expected: host header reports all boards played / Final Question ready; the host board banner and the host panel's **Next**/**Final Question** stage option open it.
- [ ] Open Final Question through the unified stage navigator (or the board-complete banner button). - Expected: no separate Final Question box; its controls appear inside **Current question**. The player display shows the Final Question category on the big card (header only shows FINAL QUESTION), the host panel shows only the category, and captains get the wager prompt on phones. The question and host answer stay hidden at this stage.
- [ ] Check who can wager: captains only, capped at their opening FJ score (0 if they choose; up to 1000 when the score is negative). - Expected: each captain phone gets the Final Question wager prompt (`prompt_fj` with correct `max_wager`); non-captains get nothing and cannot wager.
- [ ] Submit wagers from each captain; edit a wager before reveal; try an over-max wager. - Expected: valid wagers echo `fj_wager_accepted`, phone shows the saved-wager waiting screen with **Change wager**, and the moderator count climbs "x/y wagered"; edits update the value until reveal. Over-max is rejected. **Show question** stays disabled until every team has wagered.
- [ ] Click **Show question**. - Expected: the question appears on the player display and host panel, the category returns to the display header, captains switch to the answer form (`prompt_fj_answer` with locked wager), wagers can no longer change, and **Start review** appears.
- [ ] Submit answers from captains; leave one team without an answer and start review. - Expected: valid answers echo `fj_accepted` and the count climbs "x/y answered". **Start review** closes any open prompts (`prompt_closed`). A team with a locked wager but no answer is shown with the no-response placeholder, automatically marked Wrong, and loses its locked wager.
- [ ] Step through the review with ✓Correct / ✗Wrong / "Next team →". - Expected: teams are reviewed one at a time in ascending pre-FJ score order (`[i/N]`, team, wager, answer on host; team shown on display); Correct adds the wager, Wrong subtracts it; submitted answers require Correct or Wrong, while no-answer teams are already judged Wrong and only need **Next team**; Correct/Wrong disable after judging and "Next team →" enables only then; Next before judging does nothing for a submitted answer.
- [ ] Finish the review with a clear leader. - Expected: game finished; display and host panel name the single winner and final standings; scoreboard strip hides in the finished phase.
- [ ] Replay with two teams tied at the top final score (use score adjust / wagers). - Expected: finished screen/panel shows a **Tie** listing exactly the tied teams.
- [ ] After FJ finishes, try buzzing / submitting wager or FJ answers. - Expected: all ignored/rejected; phase stays finished.

## 9. Moderator panel - teams, devices, captains, kick

- [ ] Read the panel header during onboarding and a game. - Expected: moderator title, room code, phase/onboarding label, and "Board n/N · name" match the actual state; the stage dropdown/Prev/Next buttons reflect the current flow position.
- [ ] Add a team in the lobby (name field + Add team / Enter). - Expected: team appears in the panel, host setup team list, display lobby, and is joinable by phones (`get_teams`); empty name adds nothing.
- [ ] Add a team mid-game. - Expected: joins the live scoreboard at 0 immediately; phones can join it right away.
- [ ] Rename a team, then cancel the rename dialog (and try an empty name). - Expected: cancel/empty changes nothing; confirming updates the panel, scoreboards and display lobby everywhere.
- [ ] Make a phone captain, then make a second phone on the same team captain. - Expected: ★/captain state moves; exactly one captain per team; captain-only prompts (boost/FJ) now go to the new captain only.
- [ ] Toggle captain off, and try "Make captain" on an offline device. - Expected: toggle clears captaincy; captain button is disabled while the device is offline.
- [ ] Kick an online phone, then press "Join again" on its kicked screen (or reload). - Expected: phone shows the kicked reason; "Join again" clears its old token and opens the join form; it can rejoin with a fresh device (old kicked device stays disconnected and gone from team cards). Other phones unaffected.
- [ ] Kick a phone then kill/reopen its tab without "Join again". - Expected: reload also starts fresh and can join (kicked devices are removed from the registry, not permanently banned).
- [ ] Kick/detach a captain's phone. - Expected: captaincy does **not** auto-transfer; boost/FJ prompts for that team pause until a new captain is appointed.
- [ ] Create a stray (join a phone, then switch the loaded session to one lacking its team, or remove its team). - Expected: an "Unassigned phones" card appears; "Move to…" reassigns it and the phone receives `team_changed`.
- [ ] Remove a team (confirm, then cancel on a second attempt). - Expected: cancel keeps the team; confirm removes it from panel/scoreboards/lobby and disconnects its phones.
- [ ] Confirm roster controls are disabled in Final Question/finished phases. - Expected: Add/Rename/Remove are unavailable outside lobby/playing.

## 10. Moderator panel - score adjust and media controls

- [ ] Set Adjust points to a custom value (e.g. 250) and use +/− on a team during play. - Expected: button labels update to +250/−250; only that team's score changes, identically on host card, host scoreboard and display scoreboard; scores may go negative.
- [ ] Use extremes (1 and 1,000,000). - Expected: spinbox clamps to its 1–1,000,000 range; adjustments apply exactly.
- [ ] During lobby/FJ phases, check the adjust controls. - Expected: point-adjust spinbox and +/− buttons are disabled.
- [ ] On a media question (video/audio, and an `image_video_reveal` after its answer video is revealed), use Pause → Resume → Stop → Replay. - Expected: Pause freezes playback and flips to "Resume", Resume continues in place; Stop halts playback; **Replay** restarts the question media from the beginning (even after it ended).
- [ ] On any question, use the A- and A+ buttons at the top-right of the host panel's **Current question** box. - Expected: only the host panel's question and answer text changes size, together, across five steps from 12px/11px to 21px/20px with the middle step as the original 15px/14px default; A- disables at the smallest step and A+ at the largest; the chosen size stays for later questions until the app restarts; the player display, meta line, status text, and all other controls stay unchanged.
- [ ] On a text question (or with no question open), check the media controls. - Expected: media buttons are **hidden**, not shown disabled. Host actions share one contextual row beneath the full-width **Open buzzers** button: an unread text question shows only **Question read**; a media/effect question shows only its usable transport buttons (**Pause/Resume**, **Replay**, the icon-only effect-speed toggle for `pixel_image`/`zoom_image`, **Stop**, and **Spotify** as applicable); while any normal buzz is active before judging, **Reset buzz** joins that row; once a text reading is confirmed or no media is usable, the row disappears. Action groups fill the host panel in balanced equal-width rows with no unused disabled-button clutter.
- [ ] Buzz-pause a media question (§6), then press Resume. - Expected: playback resumes from the buzz point; no restart or jump to the end.
- [ ] Toggle "Open buzzers"/"Close buzzers" repeatedly. - Expected: label flips each time and phones receive the matching open/closed state.

## 11. Reset and shutdown

- [ ] "Reset to lobby…" - cancel, then confirm mid-game. - Expected: cancel keeps the game; confirm returns host to session setup and display to the welcome screen, phones get `game_reset` and return to waiting (buzzers inactive), scores/boards cleared for a fresh start.
- [ ] After reset, start the same session again and join prompts still work. - Expected: boards enabled per lobby selection again; previously kicked devices remain kicked within the same process; captains must be (re)appointed as needed.
- [ ] Close the host window. - Expected: clean quit (see §1); relaunching afterwards works with no orphaned server on the port.
