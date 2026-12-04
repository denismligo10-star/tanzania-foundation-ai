
const API_URL = "https://tanzania-foundation-ai.onrender.com";

const body = document.body;
const themeToggle = document.getElementById("themeToggle");
const themeIcon = document.getElementById("themeIcon");
const themeText = document.getElementById("themeText");
const messageInput = document.getElementById("messageInput");
const chatForm = document.getElementById("chatForm");
const messages = document.getElementById("messages");
const welcome = document.getElementById("welcome");
const newChatButton = document.getElementById("newChat");
const chatHistory = document.getElementById("chatHistory");
const sidebar = document.getElementById("sidebar");
const overlay = document.getElementById("overlay");

let chats = JSON.parse(localStorage.getItem("tanzania_ai_chats") || "[]");
let currentChatId = null;
let isSending = false;
let adminToken = ""; // Kept in memory only; never saved to localStorage.

function saveChats() {
    localStorage.setItem("tanzania_ai_chats", JSON.stringify(chats));
}

function loadTheme() {
    const savedTheme = localStorage.getItem("tanzania_ai_theme") || "light";
    body.classList.toggle("dark", savedTheme === "dark");
    updateThemeButton();
}

function updateThemeButton() {
    const dark = body.classList.contains("dark");
    themeIcon.textContent = dark ? "☀" : "☾";
    themeText.textContent = dark ? "Light mode" : "Dark mode";

    document.querySelector('meta[name="theme-color"]')
        ?.setAttribute("content", dark ? "#111111" : "#ffffff");
}

themeToggle.addEventListener("click", () => {
    body.classList.toggle("dark");
    localStorage.setItem(
        "tanzania_ai_theme",
        body.classList.contains("dark") ? "dark" : "light"
    );
    updateThemeButton();
});

function createId() {
    return Date.now().toString();
}

function renderHistory() {
    chatHistory.innerHTML = "";

    chats.slice().reverse().forEach(chat => {
        const item = document.createElement("div");
        item.className = "history-item";
        item.textContent = chat.title || "New chat";
        item.addEventListener("click", () => openChat(chat.id));
        chatHistory.appendChild(item);
    });
}

function addMessage(role, content) {
    const wrapper = document.createElement("div");
    wrapper.className = `message ${role}`;

    if (role === "assistant") {
        const avatar = document.createElement("div");
        avatar.className = "message-avatar";
        avatar.textContent = "T";
        wrapper.appendChild(avatar);
    }

    const bubble = document.createElement("div");
    bubble.className = "message-content";
    bubble.textContent = content;
    wrapper.appendChild(bubble);

    messages.appendChild(wrapper);

    const conversation = document.getElementById("conversation");
    conversation.scrollTop = conversation.scrollHeight;

    return bubble;
}

function startNewChat() {
    currentChatId = createId();
    messages.innerHTML = "";
    welcome.style.display = "block";
    messageInput.value = "";
    closeSidebar();
}

function openChat(id) {
    const chat = chats.find(item => item.id === id);
    if (!chat) return;

    currentChatId = id;
    messages.innerHTML = "";
    welcome.style.display = "none";

    chat.messages.forEach(message => {
        addMessage(message.role, message.content);
    });

    closeSidebar();
}

function saveCurrentMessage(role, content) {
    let chat = chats.find(item => item.id === currentChatId);

    if (!chat) {
        chat = {
            id: currentChatId || createId(),
            title: role === "user" ? content.slice(0, 35) : "New chat",
            messages: []
        };

        currentChatId = chat.id;
        chats.push(chat);
    }

    chat.messages.push({ role, content });
    saveChats();
    renderHistory();
}

function closeSidebar() {
    sidebar.classList.remove("open");
    overlay.classList.remove("active");
    document.getElementById("rightPanel")?.classList.remove("open");
}

function openRightPanel() {
    document.getElementById("rightPanel").classList.add("open");
    overlay.classList.add("active");
}

function openSidebar() {
    sidebar.classList.add("open");
    overlay.classList.add("active");
}

document.getElementById("menuButton")
    .addEventListener("click", openSidebar);

document.getElementById("closeSidebar")
    .addEventListener("click", closeSidebar);
document.getElementById("toggleRightPanel")
    .addEventListener("click", openRightPanel);
document.getElementById("closeRightPanel")
    .addEventListener("click", closeSidebar);

overlay.addEventListener("click", closeSidebar);
newChatButton.addEventListener("click", startNewChat);

// ---------------------------------------------------------
// AI SETTINGS (admin token required for changes)
// ---------------------------------------------------------
const settingsToggle = document.getElementById("settingsToggle");
const settingsPanel = document.getElementById("settingsPanel");
const settingsStatus = document.getElementById("settingsStatus");
const adminTokenInput = document.getElementById("adminToken");
const maxTokensInput = document.getElementById("maxTokens");
const temperatureInput = document.getElementById("temperature");
const topKInput = document.getElementById("topK");

function showSettingsStatus(message) {
    settingsStatus.textContent = message;
}

function updateSettingLabels() {
    document.getElementById("tokenValue").textContent = maxTokensInput.value;
    document.getElementById("temperatureValue").textContent = Number(temperatureInput.value).toFixed(2);
    document.getElementById("topKValue").textContent = topKInput.value;
}

async function loadAISettings() {
    try {
        const response = await fetch(`${API_URL}/settings`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Could not load settings.");
        maxTokensInput.value = data.max_new_tokens;
        temperatureInput.value = data.temperature;
        topKInput.value = data.top_k;
        updateSettingLabels();
        showSettingsStatus("Current server settings loaded. Enter admin token to save changes.");
    } catch (error) {
        showSettingsStatus("Settings error: " + error.message);
    }
}

settingsToggle.addEventListener("click", () => {
    const opening = settingsPanel.hidden;
    settingsPanel.hidden = !opening;
    if (opening) {
        openSidebar();
        loadAISettings();
    }
});

[maxTokensInput, temperatureInput, topKInput].forEach(input => {
    input.addEventListener("input", updateSettingLabels);
});

document.getElementById("saveSettings").addEventListener("click", async () => {
    adminToken = adminTokenInput.value.trim();
    if (!adminToken) {
        showSettingsStatus("Enter the TFAI_ADMIN_TOKEN configured on the backend.");
        return;
    }
    try {
        const response = await fetch(`${API_URL}/settings`, {
            method: "PUT",
            headers: {
                "Content-Type": "application/json",
                "X-TFAI-Admin-Token": adminToken
            },
            body: JSON.stringify({
                max_new_tokens: Number(maxTokensInput.value),
                temperature: Number(temperatureInput.value),
                top_k: Number(topKInput.value)
            })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Settings save failed.");
        showSettingsStatus("Saved on backend: " + JSON.stringify(data.settings));
    } catch (error) {
        showSettingsStatus("Save failed: " + error.message);
    } finally {
        adminToken = "";
        adminTokenInput.value = "";
    }
});

document.getElementById("loadDiagnostics").addEventListener("click", async () => {
    try {
        const response = await fetch(`${API_URL}/diagnostics`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Diagnostics unavailable.");
        showSettingsStatus(JSON.stringify(data, null, 2));
    } catch (error) {
        showSettingsStatus("Diagnostics error: " + error.message);
    }
});

async function sendMessage(text) {
    text = text.trim();

    if (!text || isSending) return;

    isSending = true;
    welcome.style.display = "none";

    addMessage("user", text);
    saveCurrentMessage("user", text);

    messageInput.value = "";
    messageInput.style.height = "auto";

    const reply = addMessage("assistant", "Tanzania AI inafikiria...");

    try {
        const response = await fetch(`${API_URL}/chat`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                message: text
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.detail || `Hitilafu ya server: ${response.status}`
            );
        }

        const answer = data.reply || data.response || "Hakuna jibu lililorudishwa.";

        reply.textContent = answer;
        saveCurrentMessage("assistant", answer);

    } catch (error) {
        const errorMessage =
            "Imeshindikana kupata jibu kutoka kwenye AI: " + error.message;

        reply.textContent = errorMessage;
        saveCurrentMessage("assistant", errorMessage);

    } finally {
        isSending = false;

        const conversation = document.getElementById("conversation");
        conversation.scrollTop = conversation.scrollHeight;
    }
}

chatForm.addEventListener("submit", event => {
    event.preventDefault();
    sendMessage(messageInput.value);
});

messageInput.addEventListener("input", () => {
    messageInput.style.height = "auto";
    messageInput.style.height =
        Math.min(messageInput.scrollHeight, 160) + "px";
});

messageInput.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        chatForm.requestSubmit();
    }
});

document.querySelectorAll(".suggestion").forEach(button => {
    button.addEventListener("click", () => {
        sendMessage(button.dataset.prompt);
    });
});

loadTheme();
renderHistory();
startNewChat();


// ---------------------------------------------------------
// CLOUD ACCOUNTS AND PRIVATE PROJECTS
// ---------------------------------------------------------
const API_ROOT = API_URL + "/api";
let accountToken = sessionStorage.getItem("tfai_access_token") || "";
let accountMode = "login";
let activeProjectId = null;
let projectsCache = [];

async function accountRequest(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (accountToken) headers.Authorization = "Bearer " + accountToken;
    const response = await fetch(API_ROOT + path, { ...options, headers });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(data?.detail || "Request failed (" + response.status + ")");
    return data;
}
function accountStatus(message) {
    document.getElementById("accountStatus").textContent = message;
}
function setSignedIn(user) {
    document.getElementById("accountActions").hidden = true;
    document.getElementById("accountForm").hidden = true;
    document.getElementById("signedIn").hidden = false;
    document.getElementById("accountLabel").textContent = user.email;
    accountStatus("Your projects are saved securely in the cloud.");
}
function setSignedOut() {
    accountToken = "";
    sessionStorage.removeItem("tfai_access_token");
    document.getElementById("accountActions").hidden = false;
    document.getElementById("accountForm").hidden = true;
    document.getElementById("signedIn").hidden = true;
    projectsCache = [];
    renderProjects();
    closeProjectWorkspace();
    accountStatus("Sign in to save projects in the cloud.");
}
function showAccountForm(mode) {
    accountMode = mode;
    document.getElementById("accountFormTitle").textContent = mode === "register" ? "Create account" : "Sign in";
    document.getElementById("accountPassword").autocomplete = mode === "register" ? "new-password" : "current-password";
    document.getElementById("accountForm").hidden = false;
    accountStatus(mode === "register" ? "Use a valid email and password with at least 10 characters." : "Enter your account details.");
}
async function submitAccount() {
    const email = document.getElementById("accountEmail").value.trim();
    const password = document.getElementById("accountPassword").value;
    try {
        accountStatus("Please wait...");
        const data = await accountRequest("/auth/" + accountMode, {
            method: "POST", body: JSON.stringify({ email, password })
        });
        accountToken = data.access_token;
        sessionStorage.setItem("tfai_access_token", accountToken);
        setSignedIn(data.user);
        await loadProjects();
    } catch (error) { accountStatus(error.message); }
}
async function restoreAccount() {
    if (!accountToken) return;
    try {
        const data = await accountRequest("/auth/me");
        setSignedIn(data);
        await loadProjects();
    } catch { setSignedOut(); }
}
function renderProjects() {
    const list = document.getElementById("projectsList");
    list.innerHTML = "";
    const emptyState = document.getElementById("projectsEmpty");
    if (!accountToken) { emptyState.hidden = false; return; }
    emptyState.hidden = projectsCache.length > 0;
    const create = document.createElement("button");
    create.type = "button"; create.className = "project-new"; create.textContent = "+ New project";
    create.addEventListener("click", () => openProjectWorkspace(null));
    list.appendChild(create);
    projectsCache.forEach(project => {
        const item = document.createElement("button");
        item.type = "button"; item.className = "project-item";
        item.textContent = project.name;
        item.addEventListener("click", () => openProjectWorkspace(project));
        list.appendChild(item);
    });
}
async function loadProjects() {
    try { projectsCache = await accountRequest("/projects"); renderProjects(); }
    catch (error) { accountStatus(error.message); }
}
function openProjectWorkspace(project) {
    if (!accountToken) { accountStatus("Please sign in before creating projects."); showAccountForm("login"); return; }
    activeProjectId = project?.id ?? null;
    document.getElementById("projectHeading").textContent = project ? "Edit project" : "Create project";
    document.getElementById("projectName").value = project?.name || "";
    document.getElementById("projectDescription").value = project?.description || "";
    document.getElementById("projectContent").value = project?.content || "";
    document.getElementById("deleteProject").hidden = !project;
    document.getElementById("projectStatus").textContent = "";
    document.getElementById("projectWorkspace").hidden = false;
    document.getElementById("welcome").style.display = "none";
    document.getElementById("projectWorkspace").scrollIntoView({ behavior: "smooth", block: "start" });
}
function closeProjectWorkspace() {
    document.getElementById("projectWorkspace").hidden = true;
    activeProjectId = null;
}
async function saveProject() {
    const name = document.getElementById("projectName").value.trim();
    if (!name) { document.getElementById("projectStatus").textContent = "Project name is required."; return; }
    const payload = {
        name,
        description: document.getElementById("projectDescription").value,
        content: document.getElementById("projectContent").value
    };
    try {
        const saved = await accountRequest(activeProjectId ? "/projects/" + activeProjectId : "/projects", {
            method: activeProjectId ? "PATCH" : "POST", body: JSON.stringify(payload)
        });
        activeProjectId = saved.id;
        document.getElementById("projectHeading").textContent = "Edit project";
        document.getElementById("deleteProject").hidden = false;
        document.getElementById("projectStatus").textContent = "Project saved to cloud.";
        await loadProjects();
    } catch (error) { document.getElementById("projectStatus").textContent = error.message; }
}
async function deleteProject() {
    if (!activeProjectId || !confirm("Delete this project permanently?")) return;
    try {
        await accountRequest("/projects/" + activeProjectId, { method: "DELETE" });
        closeProjectWorkspace();
        await loadProjects();
    } catch (error) { document.getElementById("projectStatus").textContent = error.message; }
}
document.getElementById("showLogin").addEventListener("click", () => showAccountForm("login"));
document.getElementById("showRegister").addEventListener("click", () => showAccountForm("register"));
document.getElementById("submitAccount").addEventListener("click", submitAccount);
document.getElementById("cancelAccount").addEventListener("click", () => { document.getElementById("accountForm").hidden = true; });
document.getElementById("signOut").addEventListener("click", setSignedOut);
document.getElementById("projectsToggle").addEventListener("click", () => {
    if (!accountToken) {
        showAccountForm("login");
        accountStatus("Sign in to access your private projects.");
    } else {
        openProjectWorkspace(null);
    }
});
document.getElementById("saveProject").addEventListener("click", saveProject);
document.getElementById("deleteProject").addEventListener("click", deleteProject);
document.getElementById("closeProject").addEventListener("click", closeProjectWorkspace);
restoreAccount();
