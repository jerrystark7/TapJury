(function () {
  "use strict";

  var STORAGE_KEY = "local-todo-v1";
  var DEFAULT_TODOS = [
    { text: "买牛奶", done: false },
    { text: "整理书架", done: true },
    { text: "给绿萝浇水", done: false }
  ];

  var listEl = document.getElementById("todo-list");
  var emptyEl = document.getElementById("empty-state");
  var countEl = document.getElementById("count-summary");
  var addForm = document.getElementById("add-form");
  var newInput = document.getElementById("new-todo-input");
  var searchEl = document.getElementById("search-input");
  var filterButtons = Array.prototype.slice.call(
    document.querySelectorAll(".filter-button")
  );

  var state = {
    todos: [],
    filter: "all",
    query: "",
    editingIndex: -1,
    editDraft: ""
  };

  function cloneTodos(todos) {
    return todos.map(function (todo) {
      return { text: todo.text, done: todo.done };
    });
  }

  function normalizeTodos(raw) {
    var out = [];
    if (!Array.isArray(raw)) {
      return out;
    }
    for (var i = 0; i < raw.length; i++) {
      var item = raw[i];
      if (!item || typeof item !== "object") {
        continue;
      }
      var text = typeof item.text === "string" ? item.text : "";
      var done = item.done === true;
      out.push({ text: text, done: done });
    }
    return out;
  }

  function readStored() {
    try {
      var rawText = window.localStorage.getItem(STORAGE_KEY);
      if (rawText === null) {
        return null;
      }
      var parsed = JSON.parse(rawText);
      if (!parsed || typeof parsed !== "object" || !Array.isArray(parsed.todos)) {
        return null;
      }
      return normalizeTodos(parsed.todos);
    } catch (err) {
      return null;
    }
  }

  function writeStored() {
    try {
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ todos: cloneTodos(state.todos) })
      );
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
    if (!parsed || typeof parsed !== "object" || !Array.isArray(parsed.todos)) {
      throw new Error("bad seed shape");
    }
    return normalizeTodos(parsed.todos);
  }

  function cleanAddressBar() {
    try {
      window.history.replaceState(null, "", "/");
    } catch (err) {
      // Ignore history restrictions; the seed was already applied.
    }
  }

  function applySeedIfPresent() {
    var params = new URLSearchParams(window.location.search);
    if (!params.has("seed")) {
      return false;
    }
    var seeded = null;
    try {
      seeded = decodeSeedParam(params.get("seed"));
    } catch (err) {
      seeded = null;
    }
    if (seeded === null) {
      cleanAddressBar();
      return false;
    }
    state.todos = seeded;
    writeStored();
    cleanAddressBar();
    return true;
  }

  function loadInitialState() {
    if (applySeedIfPresent()) {
      return;
    }
    var stored = readStored();
    if (stored === null) {
      state.todos = cloneTodos(DEFAULT_TODOS);
    } else {
      state.todos = stored;
    }
  }

  function activeCount() {
    var count = 0;
    for (var i = 0; i < state.todos.length; i++) {
      if (!state.todos[i].done) {
        count += 1;
      }
    }
    return count;
  }

  function matchesFilter(todo) {
    if (state.filter === "active") {
      return !todo.done;
    }
    if (state.filter === "done") {
      return todo.done;
    }
    return true;
  }

  function matchesQuery(todo) {
    var query = state.query.trim().toLowerCase();
    if (!query) {
      return true;
    }
    return todo.text.toLowerCase().indexOf(query) !== -1;
  }

  function renderCounts() {
    countEl.textContent =
      "共 " + state.todos.length + " 项 · 未完成 " + activeCount() + " 项";
  }

  function renderFilters() {
    filterButtons.forEach(function (button) {
      var isActive = button.getAttribute("data-filter") === state.filter;
      button.setAttribute("aria-pressed", isActive ? "true" : "false");
    });
  }

  function buildStaticRow(todo, index) {
    var li = document.createElement("li");
    li.className = "todo-item" + (todo.done ? " is-done" : "");
    li.setAttribute("data-index", String(index));

    var toggleLabel = document.createElement("label");
    toggleLabel.className = "todo-toggle";
    var checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = todo.done;
    checkbox.setAttribute("aria-label", "完成 " + todo.text);
    checkbox.addEventListener("change", function () {
      toggleTodo(index);
    });
    var textSpan = document.createElement("span");
    textSpan.className = "todo-text";
    textSpan.textContent = todo.text;
    toggleLabel.appendChild(checkbox);
    toggleLabel.appendChild(textSpan);

    var actions = document.createElement("div");
    actions.className = "todo-actions";
    var editButton = document.createElement("button");
    editButton.type = "button";
    editButton.className = "item-button edit-button";
    editButton.textContent = "编辑";
    editButton.setAttribute("aria-label", "编辑 " + todo.text);
    editButton.addEventListener("click", function () {
      startEdit(index);
    });
    var deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "item-button delete-button";
    deleteButton.textContent = "删除";
    deleteButton.setAttribute("aria-label", "删除 " + todo.text);
    deleteButton.addEventListener("click", function () {
      deleteTodo(index);
    });
    actions.appendChild(editButton);
    actions.appendChild(deleteButton);

    li.appendChild(toggleLabel);
    li.appendChild(actions);
    return li;
  }

  function buildEditRow(todo, index) {
    var li = document.createElement("li");
    li.className = "todo-item is-editing";
    li.setAttribute("data-index", String(index));

    var row = document.createElement("div");
    row.className = "edit-row";
    var input = document.createElement("input");
    input.type = "text";
    input.className = "edit-input";
    input.value = state.editDraft;
    input.setAttribute("aria-label", "编辑待办");
    input.addEventListener("input", function () {
      state.editDraft = input.value;
    });
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        saveEdit(index);
      } else if (event.key === "Escape") {
        event.preventDefault();
        cancelEdit();
      }
    });
    var saveButton = document.createElement("button");
    saveButton.type = "button";
    saveButton.className = "edit-save";
    saveButton.textContent = "保存";
    saveButton.addEventListener("click", function () {
      saveEdit(index);
    });
    var cancelButton = document.createElement("button");
    cancelButton.type = "button";
    cancelButton.className = "edit-cancel";
    cancelButton.textContent = "取消";
    cancelButton.addEventListener("click", function () {
      cancelEdit();
    });
    row.appendChild(input);
    row.appendChild(saveButton);
    row.appendChild(cancelButton);
    li.appendChild(row);
    return li;
  }

  function render() {
    renderCounts();
    renderFilters();
    listEl.textContent = "";
    var visible = [];
    for (var i = 0; i < state.todos.length; i++) {
      var todo = state.todos[i];
      if (matchesFilter(todo) && matchesQuery(todo)) {
        visible.push({ todo: todo, index: i });
      }
    }
    visible.forEach(function (entry) {
      var li =
        entry.index === state.editingIndex
          ? buildEditRow(entry.todo, entry.index)
          : buildStaticRow(entry.todo, entry.index);
      listEl.appendChild(li);
    });
    if (visible.length === 0) {
      emptyEl.hidden = false;
      if (state.todos.length === 0) {
        emptyEl.textContent = "还没有待办";
      } else if (state.query.trim() || state.filter !== "all") {
        emptyEl.textContent = "没有匹配的待办";
      } else {
        emptyEl.textContent = "还没有待办";
      }
    } else {
      emptyEl.hidden = true;
      emptyEl.textContent = "";
    }
    if (state.editingIndex !== -1) {
      var editInput = listEl.querySelector(".edit-input");
      if (editInput) {
        editInput.focus();
        var end = editInput.value.length;
        if (typeof editInput.setSelectionRange === "function") {
          editInput.setSelectionRange(end, end);
        }
      }
    }
  }

  function addTodo() {
    var text = newInput.value.trim();
    if (!text) {
      return;
    }
    state.todos.push({ text: text, done: false });
    writeStored();
    newInput.value = "";
    render();
  }

  function toggleTodo(index) {
    var todo = state.todos[index];
    if (!todo) {
      return;
    }
    todo.done = !todo.done;
    writeStored();
    render();
  }

  function startEdit(index) {
    var todo = state.todos[index];
    if (!todo) {
      return;
    }
    state.editingIndex = index;
    state.editDraft = todo.text;
    render();
  }

  function saveEdit(index) {
    var todo = state.todos[index];
    if (!todo) {
      state.editingIndex = -1;
      render();
      return;
    }
    var text = state.editDraft.trim();
    if (!text) {
      render();
      return;
    }
    todo.text = text;
    state.editingIndex = -1;
    state.editDraft = "";
    writeStored();
    render();
  }

  function cancelEdit() {
    state.editingIndex = -1;
    state.editDraft = "";
    render();
  }

  function deleteTodo(index) {
    if (!state.todos[index]) {
      return;
    }
    state.todos.splice(index, 1);
    if (state.editingIndex === index) {
      state.editingIndex = -1;
      state.editDraft = "";
    } else if (state.editingIndex > index) {
      state.editingIndex -= 1;
    }
    writeStored();
    render();
  }

  addForm.addEventListener("submit", function (event) {
    event.preventDefault();
    addTodo();
  });

  filterButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      state.filter = button.getAttribute("data-filter") || "all";
      state.editingIndex = -1;
      state.editDraft = "";
      render();
    });
  });

  searchEl.addEventListener("input", function () {
    state.query = searchEl.value;
    state.editingIndex = -1;
    state.editDraft = "";
    render();
  });

  loadInitialState();
  render();
})();
