/* NoParty! buzzer client - pure vanilla JS.
 * Protocol: docs/buzzer-protocol.md (v2). All messages are JSON over
 * ws(s)://host/buzzersocket. */
(function () {
    "use strict";

    // ---------------------------------------------------------------- DOM
    var $ = function (id) { return document.getElementById(id); };

    var els = {
        connDot: $("conn-dot"), connLabel: $("conn-label"),
        connDot2: $("conn-dot-2"), connLabel2: $("conn-label-2"),
        sessionLabel: $("session-label"),
        errorBanner: $("error-banner"),
        pages: {
            join: $("page-join"), waiting: $("page-waiting"), buzz: $("page-buzz"),
            wager: $("page-wager"), fj: $("page-fj"),
            fj_wait: $("page-fj-wait"), fj_answer: $("page-fj-answer"),
            kicked: $("page-kicked")
        },
        joinForm: $("join-form"), roomCode: $("room-code"), playerName: $("player-name"),
        teamSelect: $("team-select"), joinError: $("join-error"), joinButton: $("join-button"),
        waitingTeam: $("waiting-team-name"), captainBadge: $("captain-badge"),
        buzzButton: $("buzz-button"), buzzTeam: $("buzz-team-name"),
        buzzCaptainBadge: $("buzz-captain-badge"),
        wagerQuestion: $("wager-question"), wagerInput: $("wager-input"),
        wagerMaxLabel: $("wager-max-label"), wagerError: $("wager-error"),
        wagerChips: $("wager-chips"), wagerForm: $("wager-form"),
        fjWagerForm: $("fj-wager-form"), fjWagerInput: $("fj-wager-input"),
        fjWagerChips: $("fj-wager-chips"), fjWagerError: $("fj-wager-error"),
        fjMaxLabel: $("fj-max-label"),
        fjWaitWager: $("fj-wait-wager"),
        fjChangeWagerButton: $("fj-change-wager-button"),
        fjAnswerForm: $("fj-answer-form"), fjAnswerInput: $("fj-answer-input"),
        fjAnswerWager: $("fj-answer-wager"), fjAnswerError: $("fj-answer-error"),
        kickedReason: $("kicked-reason"), rejoinButton: $("rejoin-button"),
        toast: $("toast")
    };

    // ------------------------------------------------------------- state
    var state = {
        ws: null,
        connected: false,
        kicked: false,          // stop reconnecting forever once true
        joined: false,
        teamId: null,
        teamName: "",
        captain: false,
        buzzOpen: false,        // server buzzer gate state
        teamsLoaded: false,     // team list fetched for the current room code
        teamsRoom: null,        // room code the loaded team list belongs to
        pendingRoom: null,      // room code awaiting a get_teams response
        joining: false,         // a join request is in flight
        lastPongAt: 0,          // timestamp of last server pong
        wagerPrompt: null,      // {min, max} while a boost wager prompt is open
        fjPrompt: null,         // {max_wager} while FJ wager form is open
        fjMaxWager: null,       // FJ wager cap for this round
        fjWager: null,          // last FJ wager saved on the server
        fjAnswerPrompt: null,   // {wager} while FJ answer form is open
        lastJoin: null          // last join message, for re-binding on reconnect
    };

    var reconnectAttempts = 0;
    var reconnectTimer = null;
    var toastTimer = null;
    var errorBannerTimer = null;
    var joinCheckTimer = null;
    var heartbeatTimer = null;
    var wakeLock = null;
    var lastBuzzAt = 0;
    var BUZZ_DEBOUNCE_MS = 300;

    // ------------------------------------------------------------- pages
    function showPage(name) {
        Object.keys(els.pages).forEach(function (key) {
            els.pages[key].classList.toggle("hidden", key !== name);
        });
        document.body.dataset.page = name;
        if (name === "buzz") {
            refreshCurrentPage();
        }
    }

    // Refresh whichever "current" page depends on joined/team/captain state.
    function refreshCurrentPage() {
        if (!state.joined) {
            showPage("join");
            return;
        }
        var page = document.body.dataset.page;
        if (page === "buzz" || page === "waiting" || page === "wager" || page === "fj") {
            // update identity bits
            els.waitingTeam.textContent = state.teamName || "…";
            els.buzzTeam.textContent = state.teamName || "…";
            els.captainBadge.classList.toggle("hidden", !state.captain);
            els.buzzCaptainBadge.classList.toggle("hidden", !state.captain);
            if (page === "buzz") {
                // Only enabled while the server has the buzzers open.
                els.buzzButton.disabled = !(state.joined && state.buzzOpen);
            }
        }
    }

    // ------------------------------------------------------------- toast
    function showToast(message, kind) {
        els.toast.textContent = message;
        els.toast.className = "toast toast-" + (kind || "info");
        els.toast.classList.remove("hidden");
        clearTimeout(toastTimer);
        toastTimer = setTimeout(function () {
            els.toast.classList.add("hidden");
        }, 2600);
    }

    function showErrorBanner(message) {
        els.errorBanner.textContent = message;
        els.errorBanner.classList.remove("hidden");
        clearTimeout(errorBannerTimer);
        errorBannerTimer = setTimeout(hideErrorBanner, 4000);
    }

    function hideErrorBanner() {
        els.errorBanner.classList.add("hidden");
    }

    // --------------------------------------------------- connection UI
    function setConnectionUI(status) {
        // status: "connected" | "connecting" | "lost" | "dead"
        var dotCls = "conn-dot conn-" + status;
        var label;
        if (status === "connected") label = "Connected";
        else if (status === "connecting") label = "Connecting…";
        else if (status === "lost") label = "Connection lost - reconnecting…";
        else label = "Disconnected";
        [els.connDot, els.connDot2].forEach(function (d) { d.className = dotCls; });
        [els.connLabel, els.connLabel2].forEach(function (l) { l.textContent = label; });
    }

    // --------------------------------------------------------- device token
    function randomHex32() {
        var bytes = new Uint8Array(16);
        if (window.crypto && window.crypto.getRandomValues) {
            window.crypto.getRandomValues(bytes);
        } else {
            for (var i = 0; i < 16; i++) bytes[i] = Math.floor(Math.random() * 256);
        }
        var hex = "";
        for (var j = 0; j < bytes.length; j++) {
            hex += (bytes[j] + 0x100).toString(16).slice(1);
        }
        return hex; // 32 hex chars
    }

    function getDeviceToken() {
        var name = "noparty_token=";
        var parts = document.cookie ? document.cookie.split(";") : [];
        for (var i = 0; i < parts.length; i++) {
            var c = parts[i].replace(/^\s+/, "");
            if (c.indexOf(name) === 0) return decodeURIComponent(c.substring(name.length));
        }
        return "";
    }

    function setDeviceToken(token) {
        var d = new Date();
        d.setTime(d.getTime() + 30 * 24 * 60 * 60 * 1000); // ~30 days
        document.cookie = "noparty_token=" + encodeURIComponent(token) +
            "; expires=" + d.toUTCString() + "; path=/; SameSite=Lax" +
            (window.location.protocol === "https:" ? "; Secure" : "");
    }

    function ensureDeviceToken() {
        var token = getDeviceToken();
        if (!/^[0-9a-f]{32}$/i.test(token)) {
            token = randomHex32();
            setDeviceToken(token);
        }
        return token;
    }

    // ---------------------------------------------------------- last name
    var LAST_NAME_KEY = "noparty_last_name";

    function loadLastName() {
        try {
            return window.localStorage.getItem(LAST_NAME_KEY) || "";
        } catch (e) {
            return "";
        }
    }

    function saveLastName(name) {
        name = (name || "").trim();
        try {
            if (name) {
                window.localStorage.setItem(LAST_NAME_KEY, name);
            } else {
                window.localStorage.removeItem(LAST_NAME_KEY);
            }
        } catch (e) {
            // Private mode / storage disabled: ignore.
        }
    }

    // ------------------------------------------------------------ websocket
    function wsUrl() {
        return (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/buzzersocket";
    }

    function send(msg) {
        if (state.ws && state.ws.readyState === WebSocket.OPEN) {
            state.ws.send(JSON.stringify(msg));
            return true;
        }
        return false;
    }

    function sleepGuardClearToken() {
        document.cookie = "noparty_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; SameSite=Lax";
    }

    function requestWakeLock() {
        // Ask the browser to keep the screen awake (works on HTTPS / localhost).
        try {
            if (!navigator.wakeLock || document.visibilityState !== "visible") return;
            if (wakeLock) return;
            navigator.wakeLock.request("screen").then(function (lock) {
                wakeLock = lock;
                lock.addEventListener("release", function () { wakeLock = null; });
            }).catch(function () {});
        } catch (e) {
            // Wake Lock not available (e.g. plain HTTP LAN page).
        }
    }

    function reconnectNow() {
        if (state.kicked) return;
        var ws = state.ws;
        if (ws && ws.readyState === WebSocket.OPEN) return;
        if (ws && ws.readyState === WebSocket.CONNECTING) return;
        if (reconnectTimer !== null) {
            clearTimeout(reconnectTimer);
            reconnectTimer = null;
        }
        reconnectAttempts = 0;
        connect();
    }

    function resumeConnection() {
        requestWakeLock();
        var ws = state.ws;
        if (ws && ws.readyState === WebSocket.OPEN) {
            if (Date.now() - state.lastPongAt > 45000) {
                // Socket may be half-open after a lock/sleep: force a clean
                // reconnect (drafts survive via prompt replay + keepDraft).
                try { ws.close(); } catch (e) {}
                reconnectAttempts = 0;
                reconnectNow();
            } else {
                send({ type: "ping" });
            }
            return;
        }
        reconnectNow();
    }

    function scheduleReconnect() {
        if (state.kicked || reconnectTimer !== null) return;
        var delay = Math.min(1000 * Math.pow(2, reconnectAttempts), 30000); // 1s,2s,4s,…,30s
        reconnectAttempts += 1;
        setConnectionUI("lost");
        reconnectTimer = setTimeout(function () {
            reconnectTimer = null;
            connect();
        }, delay);
    }

    function connect() {
        if (state.kicked) return;
        setConnectionUI("connecting");
        var ws;
        try {
            ws = new WebSocket(wsUrl());
        } catch (e) {
            scheduleReconnect();
            return;
        }
        state.ws = ws;

        ws.onopen = function () {
            state.connected = true;
            state.lastPongAt = Date.now();
            reconnectAttempts = 0;
            setConnectionUI("connected");
            // After an unexpected drop, re-bind this device (the server
            // re-binds by token instead of creating a duplicate).
            if (state.joined && state.lastJoin) {
                send(state.lastJoin);
            } else {
                scheduleTeamsFetch(0);
            }
        };

        ws.onmessage = function (event) {
            var msg;
            try {
                msg = JSON.parse(event.data);
            } catch (e) {
                return;
            }
            handleServerMessage(msg);
        };

        ws.onclose = function () {
            // Ignore close events from a socket superseded by a newer connect.
            if (state.ws !== ws) return;
            state.connected = false;
            state.buzzOpen = false;
            state.ws = null;
            state.pendingRoom = null;
            state.joining = false;
            if (state.kicked) {
                setConnectionUI("dead");
                return;
            }
            if (state.joined && document.body.dataset.page === "buzz") {
                refreshCurrentPage();
            }
            scheduleReconnect();
        };

        ws.onerror = function () {
            // onclose always follows; nothing to do here.
        };
    }

    // ------------------------------------------------------ server messages
    function handleServerMessage(msg) {
        switch (msg.type) {
            case "teams":
                // Ignore responses for a room the user already edited away.
                if (!state.pendingRoom) break;
                if (
                    msg.room_code &&
                    String(msg.room_code).toUpperCase() !== state.pendingRoom
                ) {
                    break;
                }
                state.teamsRoom = state.pendingRoom;
                state.pendingRoom = null;
                state.teamsLoaded = true;
                populateTeams(msg.teams || []);
                break;

            case "error":
                handleServerError(msg);
                break;

            case "joined":
                state.kicked = false;
                state.joined = true;
                state.joining = false;
                state.lastPongAt = Date.now();
                state.teamId = msg.team ? msg.team.id : null;
                state.teamName = msg.team ? msg.team.name : "";
                state.captain = !!msg.captain;
                state.buzzOpen = !!msg.buzz_open;
                // Keep drafts only if the server says that same prompt is
                // still open; otherwise drop stale prompt state.
                var prompt = msg.prompt || null;
                if (prompt !== "wager") state.wagerPrompt = null;
                if (prompt !== "fj") state.fjPrompt = null;
                if (prompt !== "fj_answer") state.fjAnswerPrompt = null;
                if (prompt !== "fj" && prompt !== "fj_answer") {
                    state.fjMaxWager = null;
                    state.fjWager = null;
                }
                if (msg.token) {
                    setDeviceToken(msg.token);
                }
                if (state.lastJoin) {
                    if (msg.token) state.lastJoin.token = msg.token;
                    if (state.teamId) state.lastJoin.team_id = state.teamId;
                    saveLastName(state.lastJoin.name);
                }
                requestWakeLock();
                if (msg.game_started) {
                    els.sessionLabel.textContent = msg.game_started || "";
                    showPage("buzz");
                } else {
                    showPage("waiting");
                }
                refreshCurrentPage();
                break;

            case "pong":
                state.lastPongAt = Date.now();
                break;

            case "game_started":
                els.sessionLabel.textContent = msg.session || "";
                if (state.joined) showPage("buzz");
                break;

            case "game_reset":
                els.sessionLabel.textContent = "";
                state.buzzOpen = false;
                if (state.joined) {
                    state.wagerPrompt = null;
                    state.fjPrompt = null;
                    state.fjMaxWager = null;
                    state.fjWager = null;
                    state.fjAnswerPrompt = null;
                    showPage("waiting");
                }
                break;

            case "buzz_open":
                state.buzzOpen = !!msg.open;
                refreshCurrentPage();
                break;

            case "buzz_result":
                handleBuzzResult(msg);
                break;

            case "prompt_wager":
                if (state.captain) openWagerPrompt(msg);
                break;

            case "prompt_fj":
                if (state.captain) openFJWagerPrompt(msg);
                break;

            case "prompt_fj_answer":
                if (state.captain) openFJAnswerPrompt(msg);
                break;

            case "prompt_closed":
                leavePromptPage();
                break;

            case "wager_accepted":
                showToast("Wager accepted: " + msg.amount, "success");
                state.wagerPrompt = null;
                showPage("buzz");
                break;

            case "fj_wager_accepted":
                state.fjWager = msg.wager;
                state.fjPrompt = null;
                els.fjWaitWager.textContent = String(msg.wager);
                showToast("Wager saved: " + msg.wager, "success");
                if (state.fjAnswerPrompt === null) {
                    showPage("fj_wait");
                } else {
                    els.fjAnswerWager.textContent = String(msg.wager);
                }
                break;

            case "fj_accepted":
                showToast("Final Question answer submitted.", "success");
                state.fjPrompt = null;
                state.fjMaxWager = null;
                state.fjWager = null;
                state.fjAnswerPrompt = null;
                showPage("buzz");
                break;

            case "answer_result":
                if (msg.correct) {
                    showToast("Correct! " + (msg.answer || ""), "success");
                } else {
                    // Never reveal the answer after a wrong attempt - other
                    // teams may still buzz.
                    showToast("Not quite", "error");
                }
                break;

            case "team_changed":
                var oldTeamId = state.teamId;
                if (msg.team) {
                    state.teamId = msg.team.id;
                    state.teamName = msg.team.name;
                }
                if (typeof msg.captain === "boolean") state.captain = msg.captain;
                if (state.lastJoin) state.lastJoin.team_id = state.teamId;
                if (!state.captain || oldTeamId !== state.teamId) {
                    leavePromptPage();
                }
                refreshCurrentPage();
                break;

            case "captain_changed":
                state.captain = !!msg.captain;
                if (!state.captain) leavePromptPage();
                refreshCurrentPage();
                break;

            case "kicked":
                state.kicked = true;
                state.connected = false;
                state.joined = false;
                state.joining = false;
                state.lastJoin = null;
                state.teamId = null;
                state.teamName = "";
                state.captain = false;
                state.buzzOpen = false;
                state.wagerPrompt = null;
                state.fjPrompt = null;
                state.fjMaxWager = null;
                state.fjWager = null;
                state.fjAnswerPrompt = null;
                state.pendingRoom = null;
                els.sessionLabel.textContent = "";
                sleepGuardClearToken();
                if (reconnectTimer !== null) {
                    clearTimeout(reconnectTimer);
                    reconnectTimer = null;
                }
                setConnectionUI("dead");
                els.kickedReason.textContent = msg.reason || "The host removed this device.";
                showPage("kicked");
                break;

            default:
                // Unknown message types are ignored on purpose.
                break;
        }
    }

    function leavePromptPage() {
        state.wagerPrompt = null;
        state.fjPrompt = null;
        state.fjMaxWager = null;
        state.fjWager = null;
        state.fjAnswerPrompt = null;
        var page = document.body.dataset.page;
        if (
            page === "wager" || page === "fj" ||
            page === "fj_wait" || page === "fj_answer"
        ) {
            showPage("buzz");
        }
    }

    function resetTeamSelect() {
        els.teamSelect.innerHTML = '<option value="" disabled selected>Pick a team</option>';
        els.teamSelect.disabled = true;
        state.teamsLoaded = false;
        state.teamsRoom = null;
        state.pendingRoom = null;
    }

    function handleServerError(msg) {
        var code = msg.code || "";
        var message = msg.message || "Something went wrong.";
        if (code === "bad_room" || code === "bad_team" || code === "bad_name") {
            state.joining = false;
            if (code === "bad_room" || code === "bad_team") {
                // Drop the cached team list so the next fetch gets fresh data.
                resetTeamSelect();
                if (state.joined) {
                    // Team removed / room changed while we were in the game:
                    // fall back to the join page instead of stranding the phone.
                    state.joined = false;
                    state.lastJoin = null;
                    state.teamId = null;
                    state.teamName = "";
                    state.captain = false;
                    state.buzzOpen = false;
                    state.wagerPrompt = null;
                    state.fjPrompt = null;
                    state.fjMaxWager = null;
                    state.fjWager = null;
                    state.fjAnswerPrompt = null;
                    els.sessionLabel.textContent = "";
                    showPage("join");
                }
            }
            showJoinError(message);
            if (code === "bad_team") {
                // The room is still valid - refresh teams (e.g. host added one).
                var room = currentRoom();
                if (room) requestTeams(room);
            }
        } else {
            showErrorBanner(message);
            if (code === "wagers_closed") {
                var page = document.body.dataset.page;
                if (page === "fj" || page === "fj_wait") {
                    state.fjPrompt = null;
                    state.fjMaxWager = null;
                    state.fjWager = null;
                    showPage("buzz");
                }
            } else if (
                code === "no_prompt" || code === "not_captain" ||
                code === "duplicate"
            ) {
                leavePromptPage();
            }
        }
    }

    var BUZZ_RESULT_TEXT = {
        too_late: "Too late",
        closed: "Buzzer closed",
        not_open: "Buzzer closed",
        locked: "Locked"
    };

    function handleBuzzResult(msg) {
        if (msg.accepted) {
            showToast("Buzz accepted!", "success");
        } else {
            showToast(BUZZ_RESULT_TEXT[msg.reason] || "Buzz not accepted", "error");
        }
    }

    // ---------------------------------------------------------- join flow
    function showJoinError(message) {
        els.joinError.textContent = message;
        els.joinError.classList.remove("hidden");
    }

    function hideJoinError() {
        els.joinError.classList.add("hidden");
    }

    function populateTeams(teams) {
        var selected = els.teamSelect.value;
        els.teamSelect.innerHTML = "";
        var placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.disabled = true;
        placeholder.selected = true;
        placeholder.textContent = "Pick a team";
        els.teamSelect.appendChild(placeholder);
        var kept = false;
        teams.forEach(function (team) {
            var opt = document.createElement("option");
            opt.value = team.id;
            opt.textContent = team.name;
            if (team.id === selected) {
                opt.selected = true;
                kept = true;
            }
            els.teamSelect.appendChild(opt);
        });
        els.teamSelect.disabled = false;
        hideJoinError();
        if (!kept) els.teamSelect.value = "";
    }

    function currentRoom() {
        return (els.roomCode.value || "").trim().toUpperCase();
    }

    function currentName() {
        return (els.playerName.value || "").trim();
    }

    function requestTeams(room) {
        if (!room) return false;
        if (state.pendingRoom === room) return true;
        state.pendingRoom = room;
        if (!send({ type: "get_teams", room_code: room })) {
            state.pendingRoom = null;
            return false;
        }
        return true;
    }

    function sendJoin(room, name, teamId) {
        if (state.joining) return true;
        state.joining = true;
        var ok = send({
            type: "join",
            room_code: room,
            name: name,
            team_id: teamId,
            token: ensureDeviceToken()
        });
        if (!ok) {
            state.joining = false;
            showJoinError("Not connected to the server yet - try again.");
            return false;
        }
        state.lastJoin = {
            type: "join",
            room_code: room,
            name: name,
            team_id: teamId,
            token: getDeviceToken()
        };
        requestWakeLock();
        return true;
    }

    function scheduleTeamsFetch(delay) {
        clearTimeout(joinCheckTimer);
        joinCheckTimer = setTimeout(function () {
            if (state.joined || document.body.dataset.page !== "join") return;
            var room = currentRoom();
            if (!room) return;
            if (state.teamsLoaded && state.teamsRoom === room) return;
            requestTeams(room);
        }, delay);
    }

    function handleJoinSubmit(event) {
        if (event) event.preventDefault();
        if (state.joining) return;
        hideJoinError();
        hideErrorBanner();

        var room = currentRoom();
        var name = currentName();

        if (!room) { showJoinError("Please enter the room code."); return; }

        if (!state.teamsLoaded || state.teamsRoom !== room) {
            // Fetch the team list first; the player still confirms with Join.
            if (!requestTeams(room)) {
                showJoinError("Not connected to the server yet - try again.");
            } else if (name) {
                showJoinError("Loading teams - pick a team, then press Join.");
            }
            return;
        }
        if (!name) { showJoinError("Please enter your name."); return; }

        var teamId = els.teamSelect.value;
        if (!teamId) { showJoinError("Please pick a team."); return; }
        sendJoin(room, name, teamId);
    }

    // Room code changed → team list must be fetched again.
    function handleRoomCodeInput() {
        resetTeamSelect();
        hideJoinError();
        scheduleTeamsFetch(500);
    }

    // ----------------------------------------------------------- buzz button
    function doBuzz() {
        if (!state.joined || !state.buzzOpen) return;
        var now = Date.now();
        if (now - lastBuzzAt < BUZZ_DEBOUNCE_MS) return;
        if (!send({ type: "buzz" })) {
            showToast("Not connected - try again", "error");
            return;
        }
        lastBuzzAt = now;
        els.buzzButton.classList.remove("pressed");
        // force reflow so the animation can replay
        void els.buzzButton.offsetWidth;
        els.buzzButton.classList.add("pressed");
    }

    function handleBuzzKeydown(event) {
        if (event.code === "Space" || event.key === " " || event.key === "Enter") {
            if (document.body.dataset.page === "buzz") {
                event.preventDefault();
                doBuzz();
            }
        }
    }

    // --------------------------------------------------------------- wager
    function openWagerPrompt(msg) {
        var min = typeof msg.min === "number" ? msg.min : 0;
        var max = typeof msg.max === "number" ? msg.max : 1000;
        var keepDraft = state.wagerPrompt !== null;
        state.wagerPrompt = { min: min, max: max };
        els.wagerQuestion.textContent = msg.question || "BOOST!";
        els.wagerMaxLabel.textContent = max;
        if (!keepDraft) {
            els.wagerInput.value = "";
            hideInlineError(els.wagerError);
        }
        els.wagerInput.setAttribute("min", min);
        els.wagerInput.setAttribute("max", max);
        showPage("wager");
    }

    function validateWagerInput(raw, min, max) {
        var text = (raw || "").trim().replace(/[\s,]/g, "");
        if (!/^\d+$/.test(text)) return null;
        var value = parseInt(text, 10);
        if (value < min || value > max) return null;
        return value;
    }

    function hideInlineError(el) { el.classList.add("hidden"); }

    function showInlineError(el, message) {
        el.textContent = message;
        el.classList.remove("hidden");
    }

    function handleWagerSubmit(event) {
        event.preventDefault();
        if (!state.wagerPrompt) return;
        var value = validateWagerInput(
            els.wagerInput.value, state.wagerPrompt.min, state.wagerPrompt.max);
        if (value === null) {
            showInlineError(els.wagerError,
                "Enter a whole number between " + state.wagerPrompt.min +
                " and " + state.wagerPrompt.max + ".");
            return;
        }
        hideInlineError(els.wagerError);
        if (!send({ type: "wager", amount: value })) {
            showInlineError(els.wagerError, "Not connected - try again.");
            return;
        }
        // Stay on the form until the server replies wager_accepted.
    }

    function handleWagerChip(event) {
        var btn = event.target.closest ? event.target.closest(".chip") : null;
        if (!btn || !state.wagerPrompt) return;
        var pick = btn.getAttribute("data-pick");
        var min = state.wagerPrompt.min;
        var max = state.wagerPrompt.max;
        var value;
        if (pick === "max") {
            value = max;
        } else if (pick === "25") {
            value = Math.round(min + (max - min) * 0.25);
        } else if (pick === "50") {
            value = Math.round(min + (max - min) * 0.5);
        } else {
            value = min; // "0"
        }
        els.wagerInput.value = value;
        hideInlineError(els.wagerError);
    }

    // -------------------------------------------------- Final Jeopardy forms
    function openFJWagerPrompt(msg) {
        var maxWager = typeof msg.max_wager === "number" ? msg.max_wager : 1000;
        if (typeof msg.wager === "number") state.fjWager = msg.wager;
        state.fjMaxWager = maxWager;
        state.fjAnswerPrompt = null;
        els.fjMaxLabel.textContent = maxWager;
        if (state.fjWager !== null) {
            state.fjPrompt = null;
            els.fjWaitWager.textContent = String(state.fjWager);
            showPage("fj_wait");
            return;
        }
        var keepDraft = state.fjPrompt !== null;
        state.fjPrompt = { max_wager: maxWager };
        if (!keepDraft) {
            els.fjWagerInput.value = "";
            hideInlineError(els.fjWagerError);
        }
        els.fjWagerInput.setAttribute("min", "0");
        els.fjWagerInput.setAttribute("max", maxWager);
        showPage("fj");
    }

    function handleFJWagerChip(event) {
        var btn = event.target.closest ? event.target.closest(".chip") : null;
        if (!btn || !state.fjPrompt) return;
        var pick = btn.getAttribute("data-pick");
        var max = state.fjPrompt.max_wager;
        var value;
        if (pick === "max") {
            value = max;
        } else if (pick === "25") {
            value = Math.round(max * 0.25);
        } else if (pick === "50") {
            value = Math.round(max * 0.5);
        } else {
            value = 0;
        }
        els.fjWagerInput.value = value;
        hideInlineError(els.fjWagerError);
    }

    function handleFJWagerSubmit(event) {
        event.preventDefault();
        if (!state.fjPrompt) return;
        var value = validateWagerInput(
            els.fjWagerInput.value, 0, state.fjPrompt.max_wager);
        if (value === null) {
            showInlineError(els.fjWagerError,
                "Enter a whole number between 0 and " + state.fjPrompt.max_wager + ".");
            return;
        }
        hideInlineError(els.fjWagerError);
        if (!send({ type: "fj_wager", wager: value })) {
            showInlineError(els.fjWagerError, "Not connected - try again.");
            return;
        }
        // Stay on the form until the server replies fj_wager_accepted.
    }

    function handleFJChangeWager() {
        if (state.fjMaxWager === null || state.fjWager === null) return;
        state.fjPrompt = { max_wager: state.fjMaxWager };
        els.fjWagerInput.setAttribute("min", "0");
        els.fjWagerInput.setAttribute("max", state.fjMaxWager);
        els.fjWagerInput.value = state.fjWager;
        hideInlineError(els.fjWagerError);
        showPage("fj");
    }

    function openFJAnswerPrompt(msg) {
        var keepDraft = state.fjAnswerPrompt !== null;
        if (typeof msg.wager === "number") state.fjWager = msg.wager;
        state.fjPrompt = null;
        state.fjAnswerPrompt = { wager: state.fjWager };
        els.fjAnswerWager.textContent = state.fjWager === null
            ? "Saved" : String(state.fjWager);
        if (!keepDraft) {
            els.fjAnswerInput.value = "";
            hideInlineError(els.fjAnswerError);
        }
        showPage("fj_answer");
    }

    function handleFJAnswerSubmit(event) {
        event.preventDefault();
        if (!state.fjAnswerPrompt) return;
        var answer = (els.fjAnswerInput.value || "").trim();
        if (!answer) {
            showInlineError(els.fjAnswerError, "Please enter your answer.");
            return;
        }
        hideInlineError(els.fjAnswerError);
        if (!send({ type: "fj_answer", answer: answer })) {
            showInlineError(els.fjAnswerError, "Not connected - try again.");
            return;
        }
        // Stay on the form until the server replies fj_accepted.
    }

    function refreshTeamsIfOnJoin() {
        if (state.joined || document.body.dataset.page !== "join") return;
        var room = currentRoom();
        if (!room) return;
        requestTeams(room);
    }

    function rejoinAfterKick() {
        state.kicked = false;
        state.joined = false;
        state.connected = false;
        state.joining = false;
        state.teamId = null;
        state.teamName = "";
        state.captain = false;
        state.lastJoin = null;
        state.buzzOpen = false;
        state.wagerPrompt = null;
        state.fjPrompt = null;
        state.fjMaxWager = null;
        state.fjWager = null;
        state.fjAnswerPrompt = null;
        els.sessionLabel.textContent = "";
        sleepGuardClearToken();
        if (reconnectTimer !== null) {
            clearTimeout(reconnectTimer);
            reconnectTimer = null;
        }
        try {
            if (state.ws) state.ws.close();
        } catch (e) {}
        state.ws = null;
        reconnectAttempts = 0;
        resetTeamSelect();
        hideJoinError();
        showPage("join");
        connect();
        requestWakeLock();
    }

    // --------------------------------------------------------------- init
    function init() {
        // Pre-fill room code from ?room= query param.
        var params = new URLSearchParams(location.search);
        var roomParam = params.get("room");
        if (roomParam) els.roomCode.value = roomParam.trim().toUpperCase();
        var savedName = loadLastName();
        if (savedName) els.playerName.value = savedName;

        ensureDeviceToken();

        els.joinForm.addEventListener("submit", handleJoinSubmit);
        els.roomCode.addEventListener("input", handleRoomCodeInput);
        els.roomCode.addEventListener("blur", function () { scheduleTeamsFetch(0); });
        els.playerName.addEventListener("blur", function () {
            scheduleTeamsFetch(0);
        });
        els.rejoinButton.addEventListener("click", rejoinAfterKick);
        els.buzzButton.addEventListener("click", doBuzz);
        els.wagerForm.addEventListener("submit", handleWagerSubmit);
        els.wagerChips.addEventListener("click", handleWagerChip);
        els.fjWagerForm.addEventListener("submit", handleFJWagerSubmit);
        els.fjWagerChips.addEventListener("click", handleFJWagerChip);
        els.fjChangeWagerButton.addEventListener("click", handleFJChangeWager);
        els.fjAnswerForm.addEventListener("submit", handleFJAnswerSubmit);
        document.addEventListener("keydown", handleBuzzKeydown);
        document.addEventListener("pointerdown", requestWakeLock);
        document.addEventListener("visibilitychange", function () {
            if (document.visibilityState === "visible") resumeConnection();
        });
        window.addEventListener("pageshow", resumeConnection);
        window.addEventListener("focus", function () {
            requestWakeLock();
            refreshTeamsIfOnJoin();
        });
        heartbeatTimer = setInterval(function () {
            if (state.ws && state.ws.readyState === WebSocket.OPEN) {
                if (Date.now() - state.lastPongAt > 60000) {
                    // Half-open/dead socket: force a clean reconnect.
                    try { state.ws.close(); } catch (e) {}
                    reconnectAttempts = 0;
                    scheduleReconnect();
                } else {
                    send({ type: "ping" });
                }
            }
        }, 20000);

        showPage("join");
        connect();
        requestWakeLock();
        if (roomParam) scheduleTeamsFetch(300);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
