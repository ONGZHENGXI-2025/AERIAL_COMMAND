(function () {
    // Inject the floating chat UI into the body
    const chatHTML = `
    <!-- Floating Chat Toggle Button -->
    <button id="floatingChatToggleBtn" class="floating-chat-toggle">
        💬 Team Chat
    </button>

    <!-- Floating Chat Window -->
    <div id="floatingChatWindow" class="floating-chat-window" style="display: none;">
        <div class="chat-header">
            <h3>Command Chat</h3>
            <div class="chat-actions">
                <button id="generateReportBtn" class="btn btn-outline" style="padding: 2px 6px; font-size: 0.7rem;">AI Report</button>
                <button id="closeChatBtn" class="btn-icon">✖</button>
            </div>
        </div>
        <div id="chatMessages" class="chat-messages">
            <!-- Messages will appear here -->
        </div>
        <div class="chat-input-area">
            <input type="text" id="chatInput" class="rc-input" placeholder="Type message (@ai for AI)..." />
            <button id="chatSendBtn" class="btn btn-primary">Send</button>
        </div>
    </div>

    <!-- Report Modal -->
    <div id="reportModal" class="report-modal" style="display: none;">
        <div class="panel report-panel">
            <div class="panel-header">
                <h2>AI After-Action Report</h2>
                <div style="display: flex; gap: 10px;">
                    <button id="downloadPdfBtn" class="btn btn-primary" style="display:none;">Download PDF</button>
                    <button id="closeReportBtn" class="btn btn-outline">Close</button>
                </div>
            </div>
            <div id="reportContent" class="report-content" style="background: white; color: black; white-space: normal; padding: 30px; font-family: sans-serif; line-height: 1.6; max-height: 70vh; overflow-y: auto; text-align: left;">
                Generating report...
            </div>
        </div>
    </div>
    `;

    const chatContainer = document.createElement("div");
    chatContainer.innerHTML = chatHTML;
    document.body.appendChild(chatContainer);

    // Elements
    const el = {
        floatingChatToggleBtn: document.getElementById("floatingChatToggleBtn"),
        floatingChatWindow: document.getElementById("floatingChatWindow"),
        closeChatBtn: document.getElementById("closeChatBtn"),
        chatMessages: document.getElementById("chatMessages"),
        chatInput: document.getElementById("chatInput"),
        chatSendBtn: document.getElementById("chatSendBtn"),
        generateReportBtn: document.getElementById("generateReportBtn"),
        reportModal: document.getElementById("reportModal"),
        reportContent: document.getElementById("reportContent"),
        closeReportBtn: document.getElementById("closeReportBtn"),
        downloadPdfBtn: document.getElementById("downloadPdfBtn")
    };

    // Determine identity
    // If we're on rescue.html, we use sessionStorage "rescue_team_id".
    // If we're on index.html, we use "Ground Control".
    function getMyIdentity() {
        const path = window.location.pathname.toLowerCase();
        if (path.includes("rescue")) {
            return sessionStorage.getItem("rescue_team_id") || "";
        }
        return "Ground Control";
    }

    // Toggle logic
    el.floatingChatToggleBtn.addEventListener("click", () => {
        el.floatingChatWindow.style.display = "flex";
        el.floatingChatToggleBtn.style.display = "none";
        fetchChat();
    });

    el.closeChatBtn.addEventListener("click", () => {
        el.floatingChatWindow.style.display = "none";
        el.floatingChatToggleBtn.style.display = "block";
    });

    // Chat fetch and render
    let knownMessageIds = new Set();
    let isFirstChatRender = true;
    
    async function fetchChat() {
        if (el.floatingChatWindow.style.display === "none") return;
        try {
            const res = await fetch("/api/rescue/chat");
            const data = await res.json();
            if (data.ok && data.messages) {
                renderChat(data.messages);
            }
        } catch (e) {
            console.error("Failed to fetch chat:", e);
        }
    }

    function renderChat(messages) {
        if (!el.chatMessages) return;
        
        // Save current scroll state
        const isAtBottom = (el.chatMessages.scrollHeight - el.chatMessages.scrollTop - el.chatMessages.clientHeight) < 10;
        const previousScrollTop = el.chatMessages.scrollTop;
        
        el.chatMessages.innerHTML = "";
        const myId = getMyIdentity();
        messages.forEach(m => {
            const div = document.createElement("div");
            div.style.padding = "6px 10px";
            div.style.borderRadius = "4px";
            div.style.background = m.is_ai ? "rgba(76, 201, 240, 0.1)" : "rgba(255,255,255,0.05)";
            div.style.borderLeft = m.is_ai ? "3px solid #4cc9f0" : "3px solid #ff5f6d";
            div.style.fontSize = "0.9rem";
            
            const header = document.createElement("div");
            header.style.display = "flex";
            header.style.justifyContent = "space-between";
            header.style.marginBottom = "4px";
            header.style.opacity = "0.7";
            header.style.fontSize = "0.8rem";
            
            const teamSpan = document.createElement("span");
            teamSpan.textContent = m.is_ai ? "🤖 " + m.team_id : "🗣️ " + m.team_id;
            teamSpan.style.fontWeight = "bold";
            if (m.team_id === myId && myId !== "") teamSpan.style.color = "#80ed99";
            
            const timeSpan = document.createElement("span");
            timeSpan.textContent = new Date(m.created_at).toLocaleTimeString();
            
            header.appendChild(teamSpan);
            header.appendChild(timeSpan);
            
            const body = document.createElement("div");
            body.textContent = m.message_text;
            
            div.appendChild(header);
            div.appendChild(body);
            el.chatMessages.appendChild(div);
            
            if (!knownMessageIds.has(m.id)) {
                knownMessageIds.add(m.id);
                if (!isFirstChatRender && m.team_id !== myId) {
                    const cleanText = m.message_text.replace(/(<([^>]+)>)/gi, "");
                    const speech = new SpeechSynthesisUtterance(`Message from ${m.team_id}: ${cleanText}`);
                    speech.rate = 1.05;
                    window.speechSynthesis.speak(speech);
                }
            }
        });
        isFirstChatRender = false;
        
        // Restore or auto-scroll
        if (isAtBottom) {
            el.chatMessages.scrollTop = el.chatMessages.scrollHeight;
        } else {
            el.chatMessages.scrollTop = previousScrollTop;
        }
    }

    // Send chat
    async function sendChatMessage() {
        const teamId = getMyIdentity();
        if (!teamId) {
            alert("Please set a Team ID first to chat!");
            return;
        }
        const text = el.chatInput.value.trim();
        if (!text) return;
        
        el.chatInput.disabled = true;
        el.chatSendBtn.disabled = true;
        try {
            const res = await fetch("/api/rescue/chat/send", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    team_id: teamId,
                    message_text: text
                })
            });
            const data = await res.json();
            if (data.ok) {
                el.chatInput.value = "";
                await fetchChat();
            } else {
                alert("Failed to send: " + data.error);
            }
        } catch (e) {
            alert("Error sending message.");
        } finally {
            el.chatInput.disabled = false;
            el.chatSendBtn.disabled = false;
            el.chatInput.focus();
        }
    }

    el.chatSendBtn.addEventListener("click", sendChatMessage);
    el.chatInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") sendChatMessage();
    });

    // Report generation
    function loadScript(src) {
        return new Promise((resolve, reject) => {
            if (document.querySelector(`script[src="${src}"]`)) return resolve();
            const s = document.createElement("script");
            s.src = src;
            s.onload = resolve;
            s.onerror = reject;
            document.head.appendChild(s);
        });
    }

    async function generateReport() {
        el.reportModal.style.display = "flex";
        el.reportContent.innerHTML = "<p>Generating AI After-Action Report...<br/>This may take a few seconds...</p>";
        el.downloadPdfBtn.style.display = "none";
        
        try {
            await loadScript("https://cdn.jsdelivr.net/npm/marked/marked.min.js");
            
            const res = await fetch("/api/rescue/report/generate", {
                method: "POST",
                headers: { "Content-Type": "application/json" }
            });
            const data = await res.json();
            if (data.ok && data.report) {
                el.reportContent.innerHTML = marked.parse(data.report);
                el.downloadPdfBtn.style.display = "block";
            } else {
                el.reportContent.innerHTML = "<p style='color:red;'>Failed to generate report: " + (data.error || "Unknown error") + "</p>";
            }
        } catch (e) {
            el.reportContent.innerHTML = "<p style='color:red;'>Error communicating with server.</p>";
        }
    }

    el.generateReportBtn.addEventListener("click", generateReport);
    el.closeReportBtn.addEventListener("click", () => {
        el.reportModal.style.display = "none";
    });

    el.downloadPdfBtn.addEventListener("click", async () => {
        try {
            await loadScript("https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js");
            
            // Save original styles
            const originalMaxHeight = el.reportContent.style.maxHeight;
            const originalOverflow = el.reportContent.style.overflowY;
            
            // Expand fully for PDF capture
            el.reportContent.style.maxHeight = "none";
            el.reportContent.style.overflowY = "visible";

            const opt = {
                margin:       10,
                filename:     'Rescue_Operation_Report.pdf',
                image:        { type: 'jpeg', quality: 0.98 },
                html2canvas:  { scale: 2, useCORS: true, logging: false },
                jsPDF:        { unit: 'mm', format: 'a4', orientation: 'portrait' }
            };
            
            // Generate PDF
            await html2pdf().set(opt).from(el.reportContent).save();
            
            // Restore styles
            el.reportContent.style.maxHeight = originalMaxHeight;
            el.reportContent.style.overflowY = originalOverflow;
            
        } catch (e) {
            alert("Failed to load PDF engine.");
        }
    });

    // Background polling
    setInterval(fetchChat, 3000);

})();
