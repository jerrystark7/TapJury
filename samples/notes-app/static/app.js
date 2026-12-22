(function () {
  "use strict";

  var STORAGE_KEY = "local-notes-v1";
  var policy = Object.assign(
    { writeLatestOnUpdate: true },
    window.NOTES_STORE_POLICY || {}
  );

  var listEl = document.getElementById("note-list");
  var emptyEl = document.getElementById("list-empty");
  var searchEl = document.getElementById("search-input");
  var newButton = document.getElementById("new-note-button");
  var titleEl = document.getElementById("note-title");
  var bodyEl = document.getElementById("note-body");
  var saveButton = document.getElementById("save-button");
  var statusEl = document.getElementById("save-status");

  var state = {
    notes: [],
    stored: [],
    currentId: null,
    query: "",
    idCounter: 0
  };

  function cloneNote(note) {
    return { id: note.id, title: note.title, body: note.body };
  }

  function cloneNotes(notes) {
    return notes.map(cloneNote);
  }

  function makeId() {
    state.idCounter += 1;
    return "n-" + state.idCounter + "-" + Math.random().toString(36).slice(2, 8);
  }

  function normalizeNotes(raw) {
    var out = [];
    if (Array.isArray(raw)) {
      for (var i = 0; i < raw.length; i++) {
        var item = raw[i];
        if (!item || typeof item !== "object") {
          continue;
        }
        var title = typeof item.title === "string" ? item.title : "";
        var body = typeof item.body === "string" ? item.body : "";
        var id = typeof item.id === "string" && item.id ? item.id : "n-seed-" + (i + 1);
        out.push({ id: id, title: title, body: body });
      }
    }
    var seen = {};
    for (var j = 0; j < out.length; j++) {
      while (seen[out[j].id]) {
        out[j].id = out[j].id + "-" + (j + 1);
      }
      seen[out[j].id] = true;
    }
    return out;
  }

  function readStored() {
    try {
      var rawText = window.localStorage.getItem(STORAGE_KEY);
      if (!rawText) {
        return [];
      }
      var parsed = JSON.parse(rawText);
      if (!parsed || typeof parsed !== "object") {
        return [];
      }
      return normalizeNotes(parsed.notes);
    } catch (err) {
      return [];
    }
  }

  function writeStored() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ notes: state.stored }));
    } catch (err) {
      // Storage may be unavailable; the in-page state still renders.
    }
  }

  function decodeSeedParam(raw) {
    var value = String(raw || "").replace(/-/g, "+").replace(/_/g, "/");
    var remainder = value.length % 4;
    if (remainder === 1) {
      throw new Error("bad seed length");
    }
    if (remainder === 2) {
      value += "==";
    } else if (remainder === 3) {
      value += "=";
    }
    if (!/^[A-Za-z0-9+/]*={0,2}$/.test(value)) {
      throw new Error("bad seed alphabet");
    }
    var binary = window.atob(value);
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    var text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    var parsed = JSON.parse(text);
    if (!parsed || typeof parsed !== "object" || !Array.isArray(parsed.notes)) {
      throw new Error("bad seed shape");
    }
    return normalizeNotes(parsed.notes);
  }

  function cleanAddressBar() {
    try {
      window.history.replaceState(null, "", "/");
    } catch (err) {
      // Ignore history restrictions; the seed was already applied.
    }
  }

  function applySeedIfPresent() {
    var hasSeed = false;
    var seedNotes = null;
    try {
      var params = new URLSearchParams(window.location.search);
      if (params.has("seed")) {
        hasSeed = true;
        seedNotes = decodeSeedParam(params.get("seed"));
      }
    } catch (err) {
      hasSeed = true;
      seedNotes = null;
    }
    if (!hasSeed) {
      return false;
    }
    if (seedNotes === null) {
      cleanAddressBar();
      return false;
    }
    state.stored = cloneNotes(seedNotes);
    state.notes = cloneNotes(seedNotes);
    writeStored();
    cleanAddressBar();
    return true;
  }

  function loadInitialState() {
    if (applySeedIfPresent()) {
      return;
    }
    var loaded = readStored();
    state.notes = cloneNotes(loaded);
    state.stored = cloneNotes(loaded);
  }

  function findById(list, id) {
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === id) {
        return list[i];
      }
    }
    return null;
  }

  function selectedNote() {
    return state.currentId ? findById(state.notes, state.currentId) : null;
  }

  function setStatus(text) {
    statusEl.textContent = text;
  }

  function previewOf(body) {
    var compact = String(body || "").replace(/\s+/g, " ").trim();
    if (compact.length <= 28) {
      return compact;
    }
    return compact.slice(0, 28) + "…";
  }

  function renderList() {
    listEl.textContent = "";
    var query = state.query.trim().toLowerCase();
    var visible = [];
    for (var i = 0; i < state.notes.length; i++) {
      var note = state.notes[i];
      if (query) {
        var haystack = (note.title + "\n" + note.body).toLowerCase();
        if (haystack.indexOf(query) === -1) {
          continue;
        }
      }
      visible.push(note);
    }
    visible.forEach(function (note) {
      var li = document.createElement("li");
      var button = document.createElement("button");
      button.type = "button";
      button.className = "note-item";
      if (note.id === state.currentId) {
        button.className += " is-current";
        button.setAttribute("aria-current", "true");
      }
      var titleSpan = document.createElement("span");
      titleSpan.className = "note-item-title";
      titleSpan.textContent = note.title || "无标题";
      var previewSpan = document.createElement("span");
      previewSpan.className = "note-item-preview";
      previewSpan.textContent = previewOf(note.body);
      button.appendChild(titleSpan);
      button.appendChild(previewSpan);
      button.addEventListener("click", function () {
        openNote(note.id);
      });
      li.appendChild(button);
      listEl.appendChild(li);
    });
    if (visible.length === 0) {
      emptyEl.hidden = false;
      if (state.notes.length === 0) {
        emptyEl.textContent = "还没有笔记";
      } else if (query) {
        emptyEl.textContent = "没有找到匹配的笔记";
      } else {
        emptyEl.textContent = "还没有笔记";
      }
    } else {
      emptyEl.hidden = true;
      emptyEl.textContent = "";
    }
  }

  function openNote(id) {
    var note = findById(state.notes, id);
    if (!note) {
      return;
    }
    state.currentId = id;
    titleEl.value = note.title;
    bodyEl.value = note.body;
    setStatus("");
    renderList();
  }

  function startNewNote() {
    state.currentId = null;
    titleEl.value = "";
    bodyEl.value = "";
    setStatus("");
    renderList();
    titleEl.focus();
  }

  function handleEditorInput() {
    setStatus("未保存");
  }

  function saveNote() {
    var title = titleEl.value;
    var body = bodyEl.value;
    var current = selectedNote();
    if (!current) {
      if (title === "" && body === "") {
        return;
      }
      var created = { id: makeId(), title: title, body: body };
      state.notes.push(created);
      state.stored.push(cloneNote(created));
      state.currentId = created.id;
      writeStored();
      setStatus("已保存");
      renderList();
      return;
    }
    current.title = title;
    current.body = body;
    var persisted = findById(state.stored, current.id);
    if (policy.writeLatestOnUpdate) {
      if (persisted) {
        persisted.title = title;
        persisted.body = body;
      } else {
        state.stored.push(cloneNote(current));
      }
    }
    // The update path writes state.stored back as-is. With the policy flag
    // off the previously persisted record is not replaced by the edit.
    writeStored();
    setStatus("已保存");
    renderList();
  }

  function bootstrap() {
    loadInitialState();
    if (state.notes.length > 0) {
      state.currentId = state.notes[0].id;
      titleEl.value = state.notes[0].title;
      bodyEl.value = state.notes[0].body;
    } else {
      state.currentId = null;
      titleEl.value = "";
      bodyEl.value = "";
    }
    setStatus("");
    renderList();
  }

  searchEl.addEventListener("input", function () {
    state.query = searchEl.value;
    renderList();
  });
  newButton.addEventListener("click", startNewNote);
  saveButton.addEventListener("click", saveNote);
  titleEl.addEventListener("input", handleEditorInput);
  bodyEl.addEventListener("input", handleEditorInput);

  bootstrap();
})();
