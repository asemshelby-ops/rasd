// The reporting page: a chat with Rasd. Text, voice note, a photo of the pilgrim, the mock card.
// No framework and no build step.
(function () {
  "use strict";
  // A browser too old for this script leaves the page as a plain form, which the server answers itself.
  if (!window.fetch || !window.FormData) { return; }
  var T = window.RASD;
  var chat = document.getElementById("chat");
  var form = document.getElementById("composer");
  var text = document.getElementById("text");
  var hotel = document.getElementById("hotel");
  var photo = document.getElementById("pilgrim-photo");
  var card = document.getElementById("card-photo");
  var cardButton = document.getElementById("card-button");
  var record = document.getElementById("record");
  var message = document.getElementById("report-message");
  var lastCase = null; // the latest lost-pilgrim case this phone reported: the card photo goes to it
  // The token the server gives each report this phone sent: only it may answer the report or send its card.
  // It is kept in this browser, per report, so a reload keeps the open question and the card button
  // (owner's decision 122). A browser that refuses storage still works until the page is reloaded.
  var STORE_KEY = "rasd-reports";
  var KEEP = 20; // the latest reports kept on this phone
  var saved = {}; // report number -> {token, caseId, type, message, question, identified}
  try { saved = JSON.parse(window.localStorage.getItem(STORE_KEY)) || {}; } catch (e) { saved = {}; }
  // "Clear the demo cases" starts a new demo session: what this phone saved before belongs to the old one
  // (owner's decision 129).
  var SESSION_KEY = "rasd-session";
  try {
    if (window.localStorage.getItem(SESSION_KEY) !== T.session) {
      saved = {};
      window.localStorage.setItem(STORE_KEY, "{}");
      window.localStorage.setItem(SESSION_KEY, T.session);
    }
  } catch (e) { /* storage refused: memory only */ }
  function keep() {
    var ids = Object.keys(saved).map(Number).sort(function (a, b) { return b - a; });
    ids.slice(KEEP).forEach(function (id) { delete saved[id]; });
    try { window.localStorage.setItem(STORE_KEY, JSON.stringify(saved)); } catch (e) { /* storage refused: memory only */ }
  }
  function tokenOfReport(reportId) { return (saved[reportId] && saved[reportId].token) || ""; }
  function tokenOfCase(caseId) {
    for (var id in saved) { if (saved[id].caseId === caseId && saved[id].token) { return saved[id].token; } }
    return "";
  }

  // A problem interrupts a screen reader (alert); news such as "sending" waits its turn (status).
  function say(words, news) {
    message.setAttribute("role", news ? "status" : "alert");
    message.textContent = words || "";
    message.hidden = !words;
  }

  function bubble(words, mine) {
    var li = document.createElement("li");
    li.className = "bubble " + (mine ? "mine" : "theirs");
    li.setAttribute("dir", "auto");
    li.textContent = words;
    chat.appendChild(li);
    li.scrollIntoView({ block: "end" });
    return li;
  }

  // Longer than the server's worst case (speech to text, then a reading tried twice), so a slow answer is not cut off.
  var SEND_LIMIT_MS = 60000;

  function post(url, body) {
    var stop = window.AbortController ? new AbortController() : null;
    var timer = stop ? setTimeout(function () { stop.abort(); }, SEND_LIMIT_MS) : null;
    var asked = stop ? { method: "POST", body: body, signal: stop.signal } : { method: "POST", body: body };
    return fetch(url, asked).then(function (r) {
      if (timer) { clearTimeout(timer); }
      return r.json().then(function (data) { return { ok: r.ok, status: r.status, data: data }; });
    }, function (problem) {
      if (timer) { clearTimeout(timer); }
      throw problem;
    });
  }

  // Sends, and remembers what was sent: when the network fails, "send again" sends the same thing.
  var resend = document.getElementById("resend");
  var lastSend = null;
  var sendButton = form.querySelector('button[type="submit"]');
  resend.textContent = T.resend;
  // While a request is on its way, the buttons that would send another one wait.
  function busy(on) {
    sendButton.disabled = on;
    record.disabled = on;
    resend.disabled = on;
    say(on ? T.sending : "", true);
  }
  function send(url, body, after) {
    lastSend = function () { send(url, body, after); };
    resend.hidden = true;
    busy(true);
    post(url, body).then(function (result) {
      busy(false);
      lastSend = null;
      show(result);
      if (after) { after(result); }
    }).catch(function (problem) {
      busy(false);
      say(problem && problem.name === "AbortError" ? T.sendTimeout : T.sendFailed);
      resend.hidden = false;
    });
  }
  resend.addEventListener("click", function () { if (lastSend) { lastSend(); } });

  // Status back to the sender: under their report, the four steps of the case it is in.
  // The row is drawn from what the server says and asked for again every few seconds, until the case is closed.
  var followed = {}; // report number -> true while its case is still open

  function drawSteps(holder, steps) {
    holder.textContent = "";
    var row = document.createElement("ol");
    row.className = "progress";
    row.setAttribute("aria-label", T.stepsTitle);
    steps.forEach(function (step) {
      var item = document.createElement("li");
      item.className = "step step-" + step.state + " step-" + step.key;
      if (step.state === "current") { item.setAttribute("aria-current", "step"); }
      var said = document.createElement("span");
      if (step.state === "skipped") { // crossed out, and the word is written beside it
        var crossed = document.createElement("s");
        crossed.textContent = step.label;
        item.appendChild(crossed);
        said.className = "skipped-word";
        said.textContent = " " + T.stepStates.skipped;
      } else {
        item.textContent = step.label;
        said.className = "visually-hidden";
        said.textContent = " (" + T.stepStates[step.state] + ")";
      }
      item.appendChild(said);
      row.appendChild(item);
    });
    holder.appendChild(row);
  }

  function showSteps(reply, reportId, steps) {
    var old = chat.querySelector('[data-steps-of="' + reportId + '"]');
    if (old) { old.remove(); } // one row for one report: it moves under the latest answer
    var holder = document.createElement("div");
    holder.setAttribute("data-steps-of", reportId);
    reply.appendChild(holder);
    holder.setAttribute("data-drawn", JSON.stringify(steps));
    drawSteps(holder, steps);
    followed[reportId] = steps[steps.length - 1].state !== "current";
  }

  setInterval(function () {
    Object.keys(followed).forEach(function (reportId) {
      if (!followed[reportId]) { return; }
      fetch("/api/reports/" + reportId + "/status").then(function (r) { return r.ok ? r.json() : null; }).then(function (status) {
        var holder = chat.querySelector('[data-steps-of="' + reportId + '"]');
        if (!status || !holder) { return; }
        // Redrawn only when a step changed: the chat is a live region, so a redraw is read out again.
        var drawn = JSON.stringify(status.steps);
        if (holder.getAttribute("data-drawn") === drawn) { return; }
        holder.setAttribute("data-drawn", drawn);
        drawSteps(holder, status.steps);
        followed[reportId] = status.steps[status.steps.length - 1].state !== "current";
      }).catch(function () { /* the network dropped: the next round asks again */ });
    });
  }, 3000);

  function show(result) {
    if (!result.ok) { say((result.data && result.data.message) || T.wrong); return; }
    say("");
    var data = result.data;
    if (data.report_id && (data.token || saved[data.report_id])) {
      var entry = saved[data.report_id] || {};
      entry.token = data.token || entry.token;
      entry.caseId = data.case_id || entry.caseId;
      entry.type = data.type || entry.type;
      entry.message = data.message;
      entry.question = data.question || null;
      saved[data.report_id] = entry;
      keep();
    }
    if (data.identified) {
      for (var id in saved) { if (saved[id].caseId === lastCase) { saved[id].identified = true; } }
      keep();
    }
    if (data.heard) { // the voice bubble becomes what was heard: one bubble per voice note
      if (waitingVoice) { waitingVoice.textContent = T.heard + ": " + data.heard; } else { bubble(T.heard + ": " + data.heard, true); }
    }
    waitingVoice = null;
    var reply = bubble(data.message, false);
    if (data.identified) { cardButton.hidden = true; return; }
    if (data.case_id && data.type === "lost_pilgrim") { lastCase = data.case_id; } // the card is for this case only
    // The card step is now possible: one suggestion button appears above the text box. The "+" stays closed.
    if (data.type === "lost_pilgrim") { cardButton.hidden = false; }
    if (data.question) { ask(reply, data); }
    if (data.steps) { showSteps(reply, data.report_id, data.steps); }
  }

  function ask(reply, data) {
    var box = document.createElement("div");
    box.className = "options";
    var question = document.createElement("strong");
    question.textContent = data.question.text;
    reply.appendChild(document.createElement("br"));
    reply.appendChild(question);
    function sendReply(value) { // not "send": that name is the outer function this one calls
      var body = new FormData();
      body.append("reply", value);
      body.append("token", tokenOfReport(data.report_id));
      bubble(value, true);
      box.remove();
      send("/api/reports/" + data.report_id + "/answer", body, function (result) {
        // 409: the case is closed or the question was answered; it must not come back after a reload.
        if (result.status === 409 && saved[data.report_id]) { saved[data.report_id].question = null; keep(); }
      });
    }
    if (data.question.options.length) {
      data.question.options.forEach(function (option) {
        var button = document.createElement("button");
        button.type = "button";
        button.textContent = option;
        button.addEventListener("click", function () { sendReply(option); });
        box.appendChild(button);
      });
    } else {
      var input = document.createElement("input");
      input.type = "text";
      input.setAttribute("aria-label", data.question.text);
      var ok = document.createElement("button");
      ok.type = "button";
      ok.textContent = T.sendReply;
      ok.addEventListener("click", function () { if (input.value.trim()) { sendReply(input.value.trim()); } });
      // The field is inside the report form: Enter would send the form, so here it sends the reply.
      input.addEventListener("keydown", function (event) {
        if (event.key === "Enter") { event.preventDefault(); ok.click(); }
      });
      box.appendChild(input);
      box.appendChild(ok);
    }
    reply.appendChild(box);
  }

  // After a reload: the open questions come back, and the card button for a lost pilgrim not yet identified.
  Object.keys(saved).map(Number).sort(function (a, b) { return a - b; }).forEach(function (id) {
    var entry = saved[id];
    if (entry.question) { ask(bubble(entry.message, false), { report_id: id, question: entry.question }); }
    if (entry.type === "lost_pilgrim" && !entry.identified && entry.caseId) {
      lastCase = entry.caseId;
      cardButton.hidden = false;
    }
  });

  // A phone photo is several megabytes: too slow over a hotspot and too large for the card reader.
  // It is made smaller on the phone before it is sent. If that cannot be done, the photo goes as it is.
  function shrink(file, done) {
    var limit = 1600;
    if (!window.URL || !URL.createObjectURL || !/^image\//.test(file.type)) { done(file); return; }
    var picture = new Image();
    var address = URL.createObjectURL(file);
    picture.onerror = function () { URL.revokeObjectURL(address); done(file); };
    picture.onload = function () {
      URL.revokeObjectURL(address);
      var scale = Math.min(1, limit / Math.max(picture.width, picture.height));
      var canvas = document.createElement("canvas");
      canvas.width = Math.round(picture.width * scale);
      canvas.height = Math.round(picture.height * scale);
      try {
        canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(function (small) { done(small || file); }, "image/jpeg", 0.85);
      } catch (e) { done(file); }
    };
    picture.src = address;
  }

  // The text box grows with what is typed, up to its max-height in the stylesheet, then scrolls.
  function grow() {
    text.style.height = "auto";
    text.style.height = text.scrollHeight + text.offsetHeight - text.clientHeight + "px";
  }
  text.addEventListener("input", grow);

  // After a file is chosen the "+" list closes; a photo waits for the send, and the page says so.
  var more = document.getElementById("more");
  photo.addEventListener("change", function () {
    more.open = false;
    if (photo.files[0]) { say(T.photoChosen, true); }
  });

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var words = text.value.trim();
    var file = photo.files[0];
    if (!words && !file) { say(T.empty); text.focus(); return; }
    var body = new FormData();
    body.append("text", words);
    body.append("hotel", hotel.value);
    bubble(file ? (words ? T.photoSent + ": " + words : T.photoSent) : words, true);
    text.value = "";
    grow();
    photo.value = "";
    if (!file) { send("/api/reports", body); return; }
    shrink(file, function (small) {
      body.append("pilgrim_photo", small, "photo.jpg");
      send("/api/reports", body);
    });
  });

  card.addEventListener("change", function () {
    if (!card.files[0] || !lastCase) { return; }
    var chosen = card.files[0];
    bubble(T.photoSent + ": " + T.mockCard, true);
    card.value = "";
    shrink(chosen, function (small) {
      var body = new FormData();
      body.append("photo", small, "card.jpg");
      body.append("token", tokenOfCase(lastCase));
      send("/api/cases/" + lastCase + "/card", body, function (result) {
        if (result.ok && result.data.notification) { bubble(result.data.notification, false); }
      });
    });
  });

  // A sound file recorded with the phone's own recorder, for a phone whose browser will not record.
  var audioFile = document.getElementById("audio-file");
  audioFile.addEventListener("change", function () {
    more.open = false;
    if (!audioFile.files[0]) { return; }
    var body = new FormData();
    body.append("hotel", hotel.value);
    body.append("audio", audioFile.files[0]);
    audioFile.value = "";
    sendVoice(body);
  });
  var waitingVoice = null; // the sender's voice bubble, until the answer says what was heard
  function sendVoice(body) {
    waitingVoice = bubble(T.voiceSent, true);
    send("/api/voice", body);
  }

  // Voice: a phone browser only lets a page record on a secure connection. When it does not,
  // the button says so and the sender types instead.
  var recorder = null;
  var pieces = [];
  var caption = document.getElementById("record-caption");
  // The round button keeps its picture; its name and the line under it say what a tap does now.
  function setRecording(on) {
    var words = on ? T.stopAndSend : T.record;
    record.classList.toggle("recording", on);
    record.setAttribute("aria-label", words);
    if (caption) { caption.textContent = words; }
  }
  record.addEventListener("click", function () {
    if (recorder) { recorder.stop(); return; }
    if (!navigator.mediaDevices || !window.MediaRecorder) { say(T.micBlocked); return; }
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      pieces = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = function (e) { pieces.push(e.data); };
      recorder.onstop = function () {
        stream.getTracks().forEach(function (track) { track.stop(); });
        var body = new FormData();
        body.append("hotel", hotel.value);
        // The file is named after what the phone really recorded: iPhones record mp4, others webm or ogg.
        var kind = recorder.mimeType || "";
        var ending = kind.indexOf("mp4") >= 0 ? "m4a" : (kind.indexOf("ogg") >= 0 ? "ogg" : "webm");
        body.append("audio", new Blob(pieces, { type: kind }), "note." + ending);
        recorder = null;
        setRecording(false);
        sendVoice(body);
      };
      recorder.start();
      setRecording(true);
    }).catch(function () { say(T.micBlocked); });
  });
})();
