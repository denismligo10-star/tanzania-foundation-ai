
const API_URL = "https://tanzania-foundation-ai-language-preview-n7qq.onrender.com";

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
const conversationLanguageSelect = document.getElementById("conversationLanguage");

function getConversationLanguage() {
    return conversationLanguageSelect?.value === "en" ? "en" : "sw";
}

function applyConversationLanguage(language) {
    const selected = language === "en" ? "en" : "sw";
    if (conversationLanguageSelect) conversationLanguageSelect.value = selected;
}

let chats = JSON.parse(localStorage.getItem("tanzania_ai_chats") || "[]");
let currentChatId = null;
let isSending = false;
let voiceReplyRequested = false;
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
    const preferredLanguage = localStorage.getItem("tfai_default_conversation_language") || "sw";
    applyConversationLanguage(preferredLanguage);
    messages.innerHTML = "";
    welcome.style.display = "block";
    messageInput.value = "";
    closeSidebar();
}

function openChat(id) {
    const chat = chats.find(item => item.id === id);
    if (!chat) return;

    currentChatId = id;
    applyConversationLanguage(chat.language || "sw");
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
            language: getConversationLanguage(),
            messages: []
        };

        currentChatId = chat.id;
        chats.push(chat);
    }

    if (!["sw", "en"].includes(chat.language)) chat.language = getConversationLanguage();
    chat.messages.push({ role, content });
    saveChats();
    renderHistory();
}

function closeSidebar() {
    sidebar.classList.remove("open");
    overlay.classList.remove("active");
}

function openSidebar() {
    sidebar.classList.add("open");
    overlay.classList.add("active");
}

document.getElementById("menuButton")
    .addEventListener("click", openSidebar);

document.getElementById("closeSidebar")
    .addEventListener("click", closeSidebar);

overlay.addEventListener("click", closeSidebar);
newChatButton.addEventListener("click", () => startNewChat());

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
    if (opening) loadAISettings();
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

async function speakAssistantReply(answer) {
    const language = getConversationLanguage() === "en" ? "en-US" : "sw-TZ";
    const status = document.getElementById("voiceStatus");

    if (!window.speechSynthesis || typeof SpeechSynthesisUtterance === "undefined") {
        if (status) status.textContent = "Speech output is not supported by this browser.";
        return;
    }

    const synth = window.speechSynthesis;
    synth.cancel();

    // Some browsers populate their voice list asynchronously after page load.
    let voices = synth.getVoices();
    if (!voices.length) {
        voices = await new Promise(resolve => {
            let settled = false;
            const finish = () => {
                if (settled) return;
                settled = true;
                synth.removeEventListener?.("voiceschanged", onVoicesChanged);
                clearTimeout(timeoutId);
                resolve(synth.getVoices());
            };
            const onVoicesChanged = () => finish();
            const timeoutId = setTimeout(finish, 700);
            synth.addEventListener?.("voiceschanged", onVoicesChanged, { once: true });
        });
    }

    return new Promise(resolve => {
        const utterance = new SpeechSynthesisUtterance(answer);
        utterance.lang = language;
        utterance.rate = 0.96;
        utterance.pitch = 1;

        const prefix = language.split("-")[0].toLowerCase();
        const matchingVoices = voices.filter(voice =>
            String(voice.lang || "").toLowerCase().startsWith(prefix)
        );
        const selectedVoice =
            matchingVoices.find(voice => voice.lang.toLowerCase() === language.toLowerCase()) ||
            matchingVoices[0];

        if (selectedVoice) {
            utterance.voice = selectedVoice;
            if (status) status.textContent = "Speaking with " + selectedVoice.name + "…";
        } else if (status) {
            status.textContent = prefix === "sw"
                ? "No Swahili voice is installed. The browser will try its configured voice; install a Swahili voice for better pronunciation."
                : "No English voice was found. The browser will use its configured voice.";
        }

        let completed = false;
        const finish = () => {
            if (completed) return;
            completed = true;
            resolve();
        };
        utterance.onstart = () => {
            if (status) status.textContent = "Speaking…";
        };
        utterance.onend = () => {
            if (status) status.textContent = "Voice reply completed.";
            finish();
        };
        utterance.onerror = event => {
            if (status) status.textContent = "Browser voice could not speak this reply: " + (event.error || "unknown error");
            finish();
        };

        synth.speak(utterance);
    });
}

async function sendMessage(text) {
    text = text.trim();

    if (!text || isSending) return;

    isSending = true;
    welcome.style.display = "none";

    addMessage("user", text);
    saveCurrentMessage("user", text);

    messageInput.value = "";
    messageInput.style.height = "auto";

    const reply = addMessage(
        "assistant",
        getConversationLanguage() === "en" ? "Tanzania AI is thinking..." : "Tanzania AI inafikiria..."
    );

    try {
        const response = await fetch(`${API_URL}/chat`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                message: text,
                language: getConversationLanguage(),
                history: (() => {
                    const active = chats.find(chat => String(chat.id) === String(currentChatId));
                    // The current user message has already been saved locally;
                    // exclude it here because /chat appends message itself.
                    return (active?.messages || []).slice(0, -1).slice(-20)
                        .filter(item => ["user", "assistant"].includes(item.role))
                        .map(item => ({ role: item.role, content: String(item.content || "").slice(-4000) }));
                })()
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
        if (voiceReplyRequested) {
            await speakAssistantReply(answer);
        }

    } catch (error) {
        const errorMessage = getConversationLanguage() === "en"
            ? "Could not get a response from the AI: " + error.message
            : "Imeshindikana kupata jibu kutoka kwenye AI: " + error.message;

        reply.textContent = errorMessage;
        saveCurrentMessage("assistant", errorMessage);

    } finally {
        isSending = false;
        voiceReplyRequested = false;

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


// ---------------------------------------------------------
// CLOUD ACCOUNTS AND PRIVATE PROJECTS
// ---------------------------------------------------------
const API_ROOT = API_URL + "/api";
let cloudSyncInProgress = false;
let cloudSyncTimer = null;
let accountToken = sessionStorage.getItem("tfai_access_token") || "";
let accountMode = "login";
let activeProjectId = null;
let projectsCache = [];
let activeAccountUserId = null;
let cloudSyncAgain = false;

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
    activeAccountUserId = String(user.id);
    document.getElementById("accountActions").hidden = true;
    document.getElementById("accountForm").hidden = true;
    document.getElementById("signedIn").hidden = false;
    document.getElementById("accountLabel").textContent = user.email;
    accountStatus("Your projects are saved securely in the cloud.");
}
function setSignedOut() {
    activeAccountUserId = null;
    accountToken = "";
    sessionStorage.removeItem("tfai_access_token");
    document.getElementById("accountActions").hidden = false;
    document.getElementById("accountForm").hidden = true;
    document.getElementById("signedIn").hidden = true;
    projectsCache = [];
    renderProjects();
    document.getElementById("projectsList").hidden = true;
    document.getElementById("projectsToggle").setAttribute("aria-expanded", "false");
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
        await loadCloudChats();
    } catch (error) { accountStatus(error.message); }
}
async function restoreAccount() {
    if (!accountToken) return;
    try {
        const data = await accountRequest("/auth/me");
        setSignedIn(data);
        await loadProjects();
        await loadCloudChats();
    } catch { setSignedOut(); }
}
function renderProjects() {
    const list = document.getElementById("projectsList");
    list.innerHTML = "";
    if (!accountToken) return;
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
    const list = document.getElementById("projectsList");
    if (!accountToken) {
        openRightPanel();
        showAccountForm("login");
        accountStatus("Sign in to access your private projects.");
        return;
    }
    list.hidden = !list.hidden;
    document.getElementById("projectsToggle").setAttribute("aria-expanded", String(!list.hidden));
    if (!list.hidden) loadProjects();
});
document.getElementById("saveProject").addEventListener("click", saveProject);
document.getElementById("deleteProject").addEventListener("click", deleteProject);
document.getElementById("closeProject").addEventListener("click", closeProjectWorkspace);
restoreAccount();


// ---------------------------------------------------------
// CHATGPT-STYLE SIDEBARS + CHAT ORGANIZATION (browser-local)
// ---------------------------------------------------------
const chatSearchInput = document.getElementById("chatSearch");
const archiveFilterButton = document.getElementById("archiveFilter");
const rightPanel = document.getElementById("rightPanel");
let showArchivedChats = false;

function persistChatState() {
    saveChats();
    renderHistory();
    scheduleCloudChatSync();
}

function cloudConversationPayload(chat) {
    return {
        client_id: String(chat.id),
        title: (chat.title || "New chat").slice(0, 120),
        language: chat.language === "en" ? "en" : "sw",
        messages: (chat.messages || []).slice(-500).map(message => ({
            role: ["user", "assistant", "system"].includes(message.role) ? message.role : "user",
            content: String(message.content || "").slice(0, 20000)
        })),
        pinned: Boolean(chat.pinned),
        archived: Boolean(chat.archived),
        project_id: chat.projectId ? Number(chat.projectId) : null
    };
}

function scheduleCloudChatSync() {
    if (!accountToken) return;
    if (cloudSyncInProgress) { cloudSyncAgain = true; return; }
    clearTimeout(cloudSyncTimer);
    cloudSyncTimer = setTimeout(() => syncAllChatsToCloud(), 700);
}

async function syncAllChatsToCloud() {
    if (!accountToken || cloudSyncInProgress) return;
    cloudSyncInProgress = true;
    try {
        for (const chat of chats) {
            await accountRequest("/conversations", {
                method: "POST",
                body: JSON.stringify(cloudConversationPayload(chat))
            });
        }
        accountStatus("Your chats and projects are saved securely in the cloud.");
    } catch (error) {
        accountStatus("Cloud chat sync issue: " + error.message + ". Your browser copy is preserved.");
    } finally {
        cloudSyncInProgress = false;
        if (cloudSyncAgain) { cloudSyncAgain = false; scheduleCloudChatSync(); }
    }
}

async function loadCloudChats() {
    if (!accountToken) return;
    try {
        const previousOwnerId = localStorage.getItem("tfai_chat_owner_id");
        const sameAccount = previousOwnerId && activeAccountUserId && previousOwnerId === activeAccountUserId;
        const legacyUnclaimedChats = !previousOwnerId;
        const localChats = (sameAccount || legacyUnclaimedChats) && Array.isArray(chats) ? chats.slice() : [];
        const cloudChats = await accountRequest("/conversations");
        const cloudIds = new Set(cloudChats.map(chat => String(chat.id)));
        if (!cloudChats.length && localChats.length) {
            // First sign-in migration: preserve and upload existing browser conversations.
            chats = localChats;
            await syncAllChatsToCloud();
        } else {
            const localOnly = localChats.filter(chat => !cloudIds.has(String(chat.id)));
            chats = cloudChats.map(chat => ({
                id: String(chat.id),
                title: chat.title || "New chat",
                language: chat.language === "en" ? "en" : "sw",
                messages: Array.isArray(chat.messages) ? chat.messages : [],
                pinned: Boolean(chat.pinned),
                archived: Boolean(chat.archived),
                projectId: chat.project_id || null,
                updatedAt: chat.updated_at ? Date.parse(chat.updated_at) : Date.now()
            }));
            // Keep and migrate chats created on this device that are not yet in the cloud.
            for (const chat of localOnly) {
                const saved = await accountRequest("/conversations", {
                    method: "POST", body: JSON.stringify(cloudConversationPayload(chat))
                });
                chats.push({
                    ...chat,
                    id: String(saved.id),
                    updatedAt: saved.updated_at ? Date.parse(saved.updated_at) : Date.now()
                });
            }
        }
        saveChats();
        localStorage.setItem("tfai_chat_owner_id", activeAccountUserId || "");
        renderHistory();
        if (currentChatId && chats.some(chat => String(chat.id) === String(currentChatId))) {
            openChat(currentChatId);
        } else if (chats.length) {
            currentChatId = chats[0].id;
            openChat(currentChatId);
        }
        accountStatus("Your chat history and projects are saved securely in the cloud.");
    } catch (error) {
        accountStatus("Could not load cloud chats: " + error.message + ". Your browser copy is preserved.");
    }
}
function chatActionButton(label, action, chatId, danger = false) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    if (danger) button.classList.add("danger");
    button.addEventListener("click", event => {
        event.stopPropagation();
        action(chatId);
    });
    return button;
}
function renderHistory() {
    chatHistory.innerHTML = "";
    const query = (chatSearchInput?.value || "").trim().toLowerCase();
    const visible = chats
        .filter(chat => Boolean(chat.archived) === showArchivedChats)
        .filter(chat => !query || (chat.title || "").toLowerCase().includes(query) ||
            (chat.messages || []).some(message => (message.content || "").toLowerCase().includes(query)))
        .sort((a, b) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned)) ||
            Number(b.updatedAt || b.id) - Number(a.updatedAt || a.id));

    if (!visible.length) {
        const empty = document.createElement("div");
        empty.className = "history-empty";
        empty.textContent = query ? "No matching chats" : (showArchivedChats ? "No archived chats" : "Your conversations will appear here");
        chatHistory.appendChild(empty);
        return;
    }

    visible.forEach(chat => {
        const row = document.createElement("div");
        row.className = "history-row" + (chat.id === currentChatId ? " active" : "");
        const open = document.createElement("button");
        open.type = "button";
        open.className = "history-item";
        open.title = chat.title || "New chat";
        const pin = chat.pinned ? "📌 " : "";
        open.textContent = pin + (chat.title || "New chat");
        open.addEventListener("click", () => openChat(chat.id));
        row.appendChild(open);

        const more = document.createElement("button");
        more.type = "button";
        more.className = "chat-more";
        more.textContent = "•••";
        more.title = "Chat actions";
        more.setAttribute("aria-label", "Chat actions");
        const menu = document.createElement("div");
        menu.className = "chat-action-menu";
        menu.hidden = true;
        const actions = [
            [chat.pinned ? "Unpin" : "Pin", id => updateChat(id, { pinned: !chat.pinned })],
            ["Rename", renameChat],
            [chat.archived ? "Unarchive" : "Archive", id => updateChat(id, { archived: !chat.archived })],
            ["Share", shareChat],
            ["Move to project", moveChatToProject],
            ["Delete", deleteChat, true]
        ];
        actions.forEach(([label, fn, danger]) => menu.appendChild(chatActionButton(label, fn, chat.id, danger)));
        more.addEventListener("click", event => {
            event.stopPropagation();
            document.querySelectorAll(".chat-action-menu").forEach(other => { if (other !== menu) other.hidden = true; });
            menu.hidden = !menu.hidden;
        });
        row.append(more, menu);
        chatHistory.appendChild(row);
    });
}
function updateChat(id, patch) {
    const chat = chats.find(item => item.id === id);
    if (!chat) return;
    Object.assign(chat, patch, { updatedAt: Date.now() });
    persistChatState();
}
function renameChat(id) {
    const chat = chats.find(item => item.id === id);
    if (!chat) return;
    const name = prompt("Enter a new chat name:", chat.title || "New chat");
    if (name === null || !name.trim()) return;
    updateChat(id, { title: name.trim().slice(0, 100) });
}
function deleteChat(id) {
    if (!confirm("Delete this conversation from this browser? This cannot be undone.")) return;
    chats = chats.filter(item => item.id !== id);
    if (currentChatId === id) startNewChat();
    persistChatState();
    if (accountToken) {
        accountRequest("/conversations/" + encodeURIComponent(id), { method: "DELETE" }).catch(error => {
            accountStatus("Could not delete cloud copy: " + error.message);
        });
    }
}
async function shareChat(id) {
    const chat = chats.find(item => item.id === id);
    if (!chat) return;
    const text = (chat.title || "Tanzania Foundation AI chat") + "\n\n" +
        (chat.messages || []).map(message => (message.role === "user" ? "You: " : "Tanzania AI: ") + message.content).join("\n\n");
    try {
        if (navigator.share) await navigator.share({ title: chat.title || "Tanzania AI chat", text });
        else if (navigator.clipboard?.writeText) {
            await navigator.clipboard.writeText(text);
            alert("Chat copied. You can now share it.");
        } else {
            prompt("Copy this conversation:", text);
        }
    } catch (error) {
        if (error.name !== "AbortError") alert("Could not share this chat.");
    }
}
function moveChatToProject(id) {
    if (!accountToken) {
        openRightPanel();
        showAccountForm("login");
        accountStatus("Sign in to move chats into your cloud projects.");
        return;
    }
    if (!projectsCache.length) {
        openRightPanel();
        loadProjects().then(() => {
            if (!projectsCache.length) alert("Create a project first in My Projects.");
            else moveChatToProject(id);
        });
        return;
    }
    const choices = projectsCache.map((project, index) => (index + 1) + ". " + project.name).join("\n");
    const selected = prompt("Choose a project number:\n" + choices);
    if (selected === null) return;
    const project = projectsCache[Number(selected) - 1];
    if (!project) { alert("Invalid project number."); return; }
    const chat = chats.find(item => item.id === id);
    if (!chat) return;
    chat.projectId = project.id;
    chat.projectName = project.name;
    persistChatState();
    alert("Chat linked to " + project.name + ". The association will be saved to your cloud history.");
}
function openRightPanel() {
    rightPanel.classList.add("visible");
    document.body.classList.add("right-panel-open");
}
function closeRightPanel() {
    rightPanel.classList.remove("visible");
    document.body.classList.remove("right-panel-open");
}
document.getElementById("sidebarCollapse").addEventListener("click", () => {
    if (window.matchMedia("(max-width: 800px)").matches) {
        openSidebar();
        return;
    }
    document.body.classList.toggle("sidebar-collapsed");
    localStorage.setItem("tfai_sidebar_collapsed", document.body.classList.contains("sidebar-collapsed") ? "1" : "0");
});
if (localStorage.getItem("tfai_sidebar_collapsed") === "1" && window.innerWidth > 800) {
    document.body.classList.add("sidebar-collapsed");
}
document.getElementById("rightPanelToggle").addEventListener("click", () => {
    if (rightPanel.classList.contains("visible")) closeRightPanel();
    else openRightPanel();
});
document.getElementById("closeRightPanel").addEventListener("click", closeRightPanel);

const rightPanelResize = document.getElementById("rightPanelResize");
const RIGHT_PANEL_MIN_WIDTH = 260;
const RIGHT_PANEL_MAX_WIDTH = 520;
let resizePointerId = null, resizeStartX = 0, resizeStartWidth = 310;
function applyRightPanelWidth(width, persist = false) {
    if (window.matchMedia("(max-width: 800px)").matches) return;
    const maxWidth = Math.min(RIGHT_PANEL_MAX_WIDTH, Math.floor(window.innerWidth * 0.45));
    const bounded = Math.max(RIGHT_PANEL_MIN_WIDTH, Math.min(maxWidth, Math.round(width)));
    rightPanel.style.width = bounded + "px";
    rightPanel.style.flexBasis = bounded + "px";
    if (persist) localStorage.setItem("tfai_right_panel_width", String(bounded));
}
const savedRightPanelWidth = Number(localStorage.getItem("tfai_right_panel_width"));
if (Number.isFinite(savedRightPanelWidth) && savedRightPanelWidth > 0) applyRightPanelWidth(savedRightPanelWidth);
rightPanelResize.addEventListener("pointerdown", event => {
    if (window.matchMedia("(max-width: 800px)").matches) return;
    resizePointerId = event.pointerId; resizeStartX = event.clientX;
    resizeStartWidth = rightPanel.getBoundingClientRect().width || 310;
    rightPanelResize.setPointerCapture(event.pointerId);
    document.body.classList.add("resizing-right-panel"); event.preventDefault();
});
rightPanelResize.addEventListener("pointermove", event => {
    if (resizePointerId === event.pointerId) applyRightPanelWidth(resizeStartWidth + resizeStartX - event.clientX);
});
function finishRightPanelResize(event) {
    if (resizePointerId !== event.pointerId) return;
    resizePointerId = null; document.body.classList.remove("resizing-right-panel");
    applyRightPanelWidth(rightPanel.getBoundingClientRect().width || resizeStartWidth, true);
}
rightPanelResize.addEventListener("pointerup", finishRightPanelResize);
rightPanelResize.addEventListener("pointercancel", finishRightPanelResize);
rightPanelResize.addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    applyRightPanelWidth((rightPanel.getBoundingClientRect().width || 310) + (event.key === "ArrowLeft" ? 20 : -20), true);
});
conversationLanguageSelect?.addEventListener("change", () => {
    const language = getConversationLanguage();
    localStorage.setItem("tfai_default_conversation_language", language);
    const activeChat = chats.find(chat => String(chat.id) === String(currentChatId));
    if (activeChat) {
        activeChat.language = language;
        activeChat.updatedAt = Date.now();
        persistChatState();
    }
});

chatSearchInput.addEventListener("input", renderHistory);
archiveFilterButton.addEventListener("click", () => {
    showArchivedChats = !showArchivedChats;
    archiveFilterButton.classList.toggle("selected", showArchivedChats);
    archiveFilterButton.lastElementChild.textContent = showArchivedChats ? "Back to chats" : "Archived chats";
    renderHistory();
});
document.addEventListener("click", event => {
    if (!event.target.closest(".history-row")) {
        document.querySelectorAll(".chat-action-menu").forEach(menu => { menu.hidden = true; });
    }
});
const originalSaveCurrentMessage = saveCurrentMessage;
saveCurrentMessage = function(role, content) {
    originalSaveCurrentMessage(role, content);
    const chat = chats.find(item => item.id === currentChatId);
    if (chat) chat.updatedAt = Date.now();
    persistChatState();
};
const originalStartNewChat = startNewChat;
startNewChat = function() {
    originalStartNewChat();
    renderHistory();
};
renderHistory();


// ---------------------------------------------------------
// VOICE CHAT: browser speech recognition + spoken AI replies
// ---------------------------------------------------------
(() => {
    const button = document.getElementById("voiceButton");
    const language = document.getElementById("voiceLanguage");
    const status = document.getElementById("voiceStatus");
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!button || !status) return;
    if (!SpeechRecognition) {
        button.disabled = true;
        button.title = "Speech recognition is not supported by this browser.";
        status.textContent = "Voice input is not supported here. Try a recent version of Chrome or Edge.";
        return;
    }
    const recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    let listening = false;
    let finalTranscript = "";
    recognition.onstart = () => {
        listening = true;
        button.classList.add("listening");
        button.textContent = "■";
        button.setAttribute("aria-label", "Stop voice chat");
        status.textContent = "Listening… speak now.";
    };
    recognition.onresult = event => {
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i++) {
            const phrase = event.results[i][0].transcript;
            if (event.results[i].isFinal) finalTranscript += phrase;
            else interim += phrase;
        }
        messageInput.value = (finalTranscript + " " + interim).trim();
        messageInput.dispatchEvent(new Event("input"));
        status.textContent = interim ? "Listening: " + interim : "Voice captured.";
    };
    recognition.onerror = event => {
        status.textContent = "Voice input error: " + event.error;
    };
    recognition.onend = () => {
        listening = false;
        button.classList.remove("listening");
        button.textContent = "🎙";
        button.setAttribute("aria-label", "Start voice chat");
        const spoken = finalTranscript.trim();
        finalTranscript = "";
        if (spoken) {
            voiceReplyRequested = true;
            messageInput.value = spoken;
            chatForm.requestSubmit();
        } else if (status.textContent === "Listening… speak now.") {
            status.textContent = "No speech detected. Tap the microphone and try again.";
        }
    };
    button.addEventListener("click", () => {
        if (listening) {
            recognition.stop();
            return;
        }
        if (isSending) {
            status.textContent = "Wait for the current answer before starting voice chat.";
            return;
        }
        finalTranscript = "";
        recognition.lang = getConversationLanguage() === "en" ? "en-US" : "sw-TZ";
        try { recognition.start(); }
        catch (error) { status.textContent = "Could not start microphone: " + error.message; }
    });

})();

// Initialize the UI after all lexical declarations and event handlers are ready.
startNewChat();
