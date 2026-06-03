import os
import uuid
import datetime
import sqlite3  
import urllib.request  
from flask import Flask, render_template_string, request, abort, session
from flask_socketio import SocketIO, emit

app = Flask(__name__)
app.config['SECRET_KEY'] = 'VIP_SECRET_KEY_12345'
socketio = SocketIO(app, cors_allowed_origins="*", max_content_length=50 * 1024 * 1024)

DB_FILE = "chat_storage.db"

# ==========================================
# 🗄️ SİBER VERİTABANI (SQLITE) KURULUMU
# ==========================================
def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS chat_history 
                 (msg_id TEXT PRIMARY KEY, 
                  username TEXT, 
                  msg_type TEXT, 
                  text TEXT, 
                  filename TEXT, 
                  filetype TEXT, 
                  media_data TEXT)''')
    conn.commit()
    conn.close()

def save_message_to_db(msg_id, username, msg_type, text="", filename="", filetype="", media_data=""):
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("INSERT INTO chat_history VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (msg_id, username, msg_type, text, filename, filetype, media_data))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"❌ [VT Kayıt Hatası]: {e}")

def load_history_from_db():
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT * FROM chat_history")
        rows = c.fetchall()
        conn.close()
        
        history = []
        for r in rows:
            history.append({
                'msg_id': r[0],
                'username': r[1],
                'msg_type': r[2],
                'text': r[3],
                'filename': r[4],
                'filetype': r[5],
                'data': r[6],       
                'audio': r[6] if r[2] == 'voice' else '', 
                'sender_sid': None, 
                'self_destruct': False
            })
        return history
    except Exception as e:
        print(f"❌ [VT Okuma Hatası]: {e}")
        return []

init_db()

# ==========================================
# ✉️ DAVETİYE PANELİ VE AYARLAR
# ==========================================
DAVET_AYARLARI = {
    "aktif_mi": True,
    "davet_kodu": "VIP-HAMZA",       
    "arkadas_adi": "⚔️ Hamza",        
    "sure_saat": 1                   
}
DAVET_BITIS_ZAMANI = datetime.datetime.now() + datetime.timedelta(hours=DAVET_AYARLARI["sure_saat"])
AKTIF_DEV_TUNNEL_LINKI = "https://6ldnj9g4-5555.euw.devtunnels.ms/?kod=VIP-HAMZA"

# ==========================================
# 🛡️ SİBER DUVAR (FIREWALL) BEYAZ LİSTESİ
# ==========================================
ALLOWED_IPS = [
    '176.88.124.30',    # Yunus (Senin IP'n)
    '178.233.125.196',   # Kuzey (Kuzify IP'si)
    '176.88.125.232',   # ⚔️ Hamza (IP Sabitlendi!)
    '127.0.0.1',        
    '::1'               
]

connected_users = {}  # {sid: username}

def send_real_push_notification(target_user, sender_name):
    topic_map = {
        "⚔️ Kuzify": "yunus_vip_chat_kuzify_alert_system",
        "⚔️ Hamza": "yunus_vip_chat_hamza_alert_system"
    }
    topic = topic_map.get(target_user)
    if not topic: return
    message_body = f"{sender_name} seni VIP Güvenli Sohbet Odasına çağırıyor! Katılmak için bildirime tıkla."
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=message_body.encode('utf-8'), method='POST')
        req.add_header('Title', '🚨 VIP SİBER DÜRTME')
        req.add_header('Priority', 'high')  
        req.add_header('Tags', 'lock,zap,warning') 
        req.add_header('Click', AKTIF_DEV_TUNNEL_LINKI) 
        urllib.request.urlopen(req)
        print(f"🔒 [Siber Push] {target_user} cihazına kapalı ekran bildirimi fırlatıldı!")
    except Exception as e:
        print(f"❌ [Push Hatası]: {e}")


HTML_CODE = """
<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WhatsApp VIP Web</title>
    <script src="https://cdn.socket.io/4.7.5/socket.io.min.js"></script>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
        body { background-color: #0c1317; display: flex; justify-content: center; align-items: center; height: 100vh; overflow: hidden; }
        #chat-container { width: 100%; max-width: 1600px; height: 100vh; background-color: #111b21; display: flex; position: relative; }
        #sidebar { width: 30%; min-width: 340px; max-width: 450px; background-color: #111b21; border-right: 1px solid #222d34; display: flex; flex-direction: column; }
        .sidebar-header { background-color: #202c33; height: 60px; padding: 10px 16px; display: flex; align-items: center; justify-content: space-between; }
        .my-avatar { width: 40px; height: 40px; background-color: #53bdeb; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-weight: bold; color: #fff; }
        .search-container { background-color: #111b21; padding: 8px 14px; border-bottom: 1px solid #222d34; }
        .search-box { width: 100%; background-color: #202c33; border: none; padding: 8px 12px 8px 35px; border-radius: 8px; color: #d1d7db; font-size: 14px; outline: none; }
        #user-list { list-style: none; overflow-y: auto; flex: 1; }
        .user-item { display: flex; align-items: center; gap: 15px; padding: 12px 16px; border-bottom: 1px solid #222d34; cursor: pointer; transition: background 0.1s; }
        .user-item:hover { background-color: #202c33; }
        .user-item.active-chat { background-color: #2a3942; }
        .avatar-box { width: 48px; height: 48px; background-color: #6f7478; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-weight: bold; font-size: 18px; color: #fff; }
        .user-info { display: flex; flex-direction: column; gap: 4px; flex: 1; }
        .user-name { font-size: 16px; font-weight: 400; color: #e9edef; }
        .user-status { font-size: 13px; color: #8696a0; display: flex; align-items: center; gap: 5px; }
        .status-dot { width: 10px; height: 10px; background-color: #8696a0; border-radius: 50%; display: inline-block; }
        .status-dot.online { background-color: #00a884; box-shadow: 0 0 8px #00a884; }
        #main-chat { flex: 1; display: flex; flex-direction: column; background-color: #0b141a; position: relative; }
        #chat-header { background-color: #202c33; height: 60px; padding: 10px 16px; display: flex; align-items: center; border-bottom: 1px solid #222d34; z-index: 10; }
        .chat-header-info { display: flex; flex-direction: column; gap: 2px; margin-left: 10px; }
        .chat-header-title { font-size: 16px; font-weight: 500; color: #e9edef; }
        .chat-header-status { font-size: 13px; color: #8696a0; }
        .header-controls { margin-left: auto; display: flex; gap: 8px; }
        .icon-btn { background: transparent; border: none; color: #aebac1; padding: 8px 14px; font-size: 14px; border-radius: 20px; cursor: pointer; transition: all 0.2s; font-weight: bold; }
        #call-btn { background-color: #00a884; color: #111b21; }
        #call-btn:hover { background-color: #00bfa5; }
        #push-btn { background-color: #ff9800; color: #111b21; display: none; }
        #push-btn:hover { background-color: #ffb74d; }
        #video-area { display: none; background-color: #111b21; padding: 15px; gap: 15px; justify-content: center; align-items: center; border-bottom: 1px solid #222d34; }
        .video-box { position: relative; width: 45%; height: 200px; background: #000; border-radius: 8px; overflow: hidden; border: 2px solid #00a884; }
        .video-box video { width: 100%; height: 100%; object-fit: cover; }
        
        #messages { flex: 1; padding: 20px 5%; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; background-color: #0b141a; background-image: radial-gradient(rgba(32, 44, 51, 0.4) 1px, transparent 0); background-size: 24px 24px; }
        .msg-line { display: flex; width: 100%; flex-direction: column; }
        .msg-item { max-width: 60%; padding: 6px 10px 8px 10px; border-radius: 7px; font-size: 14.2px; line-height: 1.4; position: relative; color: #e9edef; word-wrap: break-word; box-shadow: 0 1px 1px rgba(0,0,0,0.2); }
        .msg-me { background-color: #005c4b; align-self: flex-end; border-top-right-radius: 0; }
        .msg-other { background-color: #202c33; align-self: flex-start; border-top-left-radius: 0; }
        .msg-username { font-size: 12px; font-weight: bold; color: #53bdeb; margin-bottom: 3px; display: block; }
        .voice-player { display: block; margin-top: 5px; max-width: 100%; }
        
        /* ✍️ CANLI YAZIYOR GÖSTERGESİ STİLİ */
        #typing-indicator { padding: 8px 5%; font-size: 13.5px; color: #00a884; font-style: italic; min-height: 32px; background-color: #0b141a; font-weight: 500; transition: all 0.2s ease; }
        
        .msg-meta-sub { display: flex; align-items: center; justify-content: flex-end; gap: 4px; font-size: 10.5px; color: #8696a0; margin-top: 2px; }
        .msg-ticks { font-weight: bold; font-size: 13px; color: #8696a0; }
        .tick-blue { color: #53bdeb; }
        .ghost-timer { color: #ff5252; font-weight: bold; }
        .msg-media { max-width: 100%; max-height: 250px; border-radius: 6px; margin-top: 5px; display: block; }
        .file-download-box { display: flex; align-items: center; gap: 10px; background-color: #26353d; padding: 10px; border-radius: 6px; margin-top: 5px; text-decoration: none; color: #e9edef; font-size: 13.5px; border: 1px solid #374248; }
        #input-area { background-color: #202c33; padding: 10px 24px; display: flex; align-items: center; gap: 12px; }
        #message { flex: 1; padding: 10px 16px; background-color: #2a3942; border: none; color: #d1d7db; border-radius: 8px; outline: none; font-size: 15px; }
        .action-btn { background: transparent; border: none; font-size: 22px; cursor: pointer; color: #8696a0; display: flex; align-items: center; justify-content: center; width: 36px; height: 36px; border-radius: 50%; transition: all 0.1s; }
        .action-btn:hover { background-color: #374248; color: #d1d7db; }
        #ghost-btn.active { background-color: #ff5252 !important; color: #fff !important; }
        #emoji-picker { display: none; position: absolute; bottom: 65px; left: 24px; background-color: #2a3942; border: 1px solid #374248; border-radius: 8px; padding: 10px; width: 315px; max-height: 200px; overflow-y: auto; z-index: 100; }
        .emoji-item { font-size: 22px; padding: 4px; cursor: pointer; display: inline-block; width: 38px; text-align: center; }
    </style>
</head>
<body>

    <div id="chat-container">
        <div id="sidebar">
            <div class="sidebar-header">
                <div class="my-avatar" id="my-avatar-logo">V</div>
                <h4 style="color: #aebac1; font-size: 14px;">CyberShield V3</h4>
            </div>
            <div class="search-container">
                <input type="text" class="search-box" placeholder="Aratın veya yeni sohbet başlatın">
            </div>
            <ul id="user-list"></ul>
        </div>

        <div id="main-chat">
            <div id="chat-header">
                <div class="avatar-box" style="width:40px; height:40px; font-size:15px;" id="header-avatar">C</div>
                <div class="chat-header-info">
                    <div class="chat-header-title" id="main-chat-title">Güvenli VIP Kanalı</div>
                    <div class="chat-header-status" id="main-chat-status">Katılımcı seçin...</div>
                </div>
                <div class="header-controls">
                    <button id="push-btn" class="icon-btn" onclick="triggerOfflinePush()">📲 Telefona Kapalı Ekran Bildirimi Uçur</button>
                    <button id="call-btn" class="icon-btn" onclick="toggleCall()">📞 Ara</button>
                </div>
            </div>
            
            <div id="video-area">
                <div class="video-box"><video id="localVideo" autoplay muted playsinline></video></div>
                <div class="video-box"><video id="remoteVideo" autoplay playsinline></video></div>
            </div>

            <div id="messages"></div>
            
            <div id="typing-indicator"></div>
            
            <div id="input-area">
                <button id="emoji-btn" class="action-btn" onclick="toggleEmojiPicker()">😀</button>
                <button id="file-btn" class="action-btn" onclick="triggerFileInput()">📎</button>
                <button id="mic-btn" class="action-btn" onclick="toggleVoiceRecord()">🎙️</button>
                <button id="ghost-btn" class="action-btn" onclick="toggleGhostMode()">🕵️‍♂️</button>
                
                <input type="text" id="message" placeholder="Mesaj yazın..." onkeypress="handleEnter(event)" oninput="handleTypingNotification()">
                
                <button id="send-btn" class="action-btn" onclick="sendMessage()">➤</button>
                <input type="file" id="file-input" style="display: none;" onchange="handleFileSelect(event)" multiple>
                <div id="emoji-picker"></div>
            </div>
        </div>
    </div>

    <script>
        const socket = io();
        let selectedUser = "";
        let myName = ""; 
        let mediaRecorder, audioChunks = [], isRecording = false;
        let localStream = null;
        let ghostModeActive = false;
        
        // Yazıyor mekanizması için JS değişkenleri
        let typingTimeout = null;
        let amITyping = false;

        function escapeHtml(text) { return text ? text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#039;") : ""; }

        socket.on('init_client', function(data) {
            myName = data.my_name;
            document.getElementById('my-avatar-logo').textContent = myName.replace(/[^a-zA-Z0-9]/g, '').charAt(0).toUpperCase();
        });

        socket.on('load_history', function(history) {
            const container = document.getElementById('messages');
            container.innerHTML = ''; 
            history.forEach(function(data) {
                renderSingleMessage(data, true);
            });
            container.scrollTop = container.scrollHeight;
        });

        // ✍️ SERVER'DAN GELEN YAZIYOR DURUMUNU YAKALAMA
        socket.on('typing_status_broadcast', function(data) {
            const indicatorDiv = document.getElementById('typing-indicator');
            if (data.is_typing) {
                indicatorDiv.textContent = `💬 ${data.username} yazıyor...`;
            } else {
                indicatorDiv.textContent = ""; // Yazmayı bırakınca temizle
            }
        });

        // ✍️ KLAVYEYE DOKUNULDUĞUNDA TETİKLENEN DETEKTÖR
        function handleTypingNotification() {
            if (!amITyping) {
                amITyping = true;
                socket.emit('typing_status', { is_typing: true });
            }

            // Önceki zamanlayıcıyı sıfırla (yazmaya devam ediyor)
            clearTimeout(typingTimeout);

            // 1.5 saniye boyunca hiçbir tuşa basılmazsa durdurma sinyali gönder
            typingTimeout = setTimeout(() => {
                amITyping = false;
                socket.emit('typing_status', { is_typing: false });
            }, 1500);
        }

        function clickUserItem(name, isOnline) {
            selectedUser = name;
            document.getElementById('main-chat-title').textContent = name;
            document.getElementById('header-avatar').textContent = name.replace(/[^a-zA-Z0-9ĞŞİÇÖÜğşicöü]/g, '').charAt(0).toUpperCase();
            if(isOnline) {
                document.getElementById('main-chat-status').textContent = "çevrimiçi";
                document.getElementById('push-btn').style.display = "none";
                document.getElementById('call-btn').style.display = "block";
            } else {
                document.getElementById('main-chat-status').textContent = "çevrimdışı (kapalı)";
                document.getElementById('push-btn').style.display = "block";
                document.getElementById('call-btn').style.display = "none";
            }
        }

        function triggerOfflinePush() {
            if(!selectedUser) return;
            socket.emit('trigger_real_offline_push', { target_user: selectedUser });
            alert(selectedUser + " kullanıcısının kapalı olan telefonuna anlık sistem push bildirimi fırlatıldı!");
        }

        function renderSingleMessage(data, isHistory = false) {
            const container = document.getElementById('messages');
            const isMe = data.username === myName || (data.sender_sid && data.sender_sid === socket.id);
            const msgLine = document.createElement('div'); msgLine.className = 'msg-line'; msgLine.id = 'line-' + data.msg_id;
            
            let contentHtml = '';
            if (data.msg_type === 'text') {
                contentHtml = `<span class="msg-text-content" id="text-${data.msg_id}">${escapeHtml(data.text)}</span>`;
            } else if (data.msg_type === 'file') {
                if (data.filetype && data.filetype.startsWith('image/')) {
                    contentHtml = `<img src="${data.data}" class="msg-media" alt="Resim">`;
                } else {
                    contentHtml = `<a href="${data.data}" download="${escapeHtml(data.filename)}" class="file-download-box">📂 ${escapeHtml(data.filename)} (İndir)</a>`;
                }
            } else if (data.msg_type === 'voice') {
                contentHtml = `<audio src="${data.audio}" controls class="voice-player"></audio>`;
            }

            const tickClass = isHistory ? "msg-ticks tick-blue" : "msg-ticks";
            const ticks = isHistory ? "✓✓" : "✓";

            msgLine.innerHTML = `
                <div class="msg-item ${isMe ? 'msg-me' : 'msg-other'}">
                    <span class="msg-username">${data.username}</span>
                    ${contentHtml}
                    <div class="msg-meta-sub">
                        <span class="ghost-timer" id="timer-${data.msg_id}"></span>
                        <span class="${tickClass}" id="tick-${data.msg_id}">${ticks}</span>
                    </div>
                </div>
            `;
            
            container.appendChild(msgLine);
            container.scrollTop = container.scrollHeight;

            if (data.self_destruct && !isHistory) {
                let timerValue = 7;
                const timerSpan = document.getElementById('timer-' + data.msg_id);
                if(timerSpan) timerSpan.textContent = `🕵️‍♂️ ${timerValue}s`;
                let countdown = setInterval(() => {
                    timerValue--;
                    if(timerSpan) timerSpan.textContent = `🕵️‍♂️ ${timerValue}s`;
                    if(timerValue <= 0) { clearInterval(countdown); msgLine.remove(); }
                }, 1000);
            }
        }

        socket.on('message_broadcast', function(data) {
            renderSingleMessage(data, false);
        });

        function sendMessage() {
            const msgInput = document.getElementById('message');
            if (msgInput.value.trim() !== "") {
                // Mesaj gönderildiğinde yazıyor durumunu hemen kapat
                clearTimeout(typingTimeout);
                amITyping = false;
                socket.emit('typing_status', { is_typing: false });

                socket.emit('new_message', { text: msgInput.value, self_destruct: ghostModeActive });
                msgInput.value = '';
            }
        }

        function triggerFileInput() { document.getElementById('file-input').click(); }
        function handleFileSelect(event) {
            const files = event.target.files;
            for (let i = 0; i < files.length; i++) {
                const reader = new FileReader();
                reader.onload = function(e) { socket.emit('file_message', { filename: files[i].name, filetype: files[i].type, data: e.target.result, self_destruct: ghostModeActive }); };
                reader.readAsDataURL(files[i]);
            }
        }

        async function toggleVoiceRecord() {
            const micBtn = document.getElementById('mic-btn');
            if (!isRecording) {
                try {
                    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                    mediaRecorder = new MediaRecorder(stream); audioChunks = [];
                    mediaRecorder.ondataavailable = e => { audioChunks.push(e.data); };
                    mediaRecorder.onstop = () => {
                        const audioBlob = new Blob(audioChunks, { type: 'audio/webm' });
                        const reader = new FileReader(); reader.readAsDataURL(audioBlob);
                        reader.onloadend = () => { socket.emit('voice_message', { audio: reader.result, self_destruct: ghostModeActive }); };
                    };
                    mediaRecorder.start(); isRecording = true; micBtn.textContent = '🛑';
                } catch (err) { alert('Mikrofon hatası!'); }
            } else { mediaRecorder.stop(); isRecording = false; micBtn.textContent = '🎙️'; }
        }

        async function toggleCall() {
            if (!localStream) {
                localStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
                document.getElementById('localVideo').srcObject = localStream;
                document.getElementById('video-area').style.display = 'flex';
                socket.emit('webrtc-signaling', { type: 'ready' });
            } else {
                localStream.getTracks().forEach(t => t.stop()); localStream = null;
                document.getElementById('video-area').style.display = 'none';
            }
        }

        const emojiList = ['😀','😁','😂','🤣','😊','😍','😘','😜','😎','👑','⚔️','🔥','🚀','💯','✅'];
        const picker = document.getElementById('emoji-picker');
        emojiList.forEach(e => {
            const s = document.createElement('span'); s.className = 'emoji-item'; s.textContent = e;
            s.onclick = () => { document.getElementById('message').value += e; handleTypingNotification(); };
            picker.appendChild(s);
        });
        function toggleEmojiPicker() { picker.style.display = picker.style.display === 'block' ? 'none' : 'block'; }
        function toggleGhostMode() { ghostModeActive = !ghostModeActive; document.getElementById('ghost-btn').classList.toggle('active', ghostModeActive); }
        function handleEnter(e) { if(e.key === 'Enter') sendMessage(); }

        socket.on('update_users', function(onlineUsers) {
            const systemUsers = ["👑 Yunus (Yönetici)", "⚔️ Kuzify", "⚔️ Hamza"];
            const userListUl = document.getElementById('user-list');
            userListUl.innerHTML = ''; 
            systemUsers.forEach(user => {
                const isOnline = onlineUsers.includes(user);
                const firstLetter = user.replace(/[^a-zA-Z0-9ĞŞİÇÖÜğşicöü]/g, '').charAt(0).toUpperCase();
                const li = document.createElement('li');
                li.className = 'user-item';
                if(selectedUser === user) li.classList.add('active-chat');
                li.onclick = () => {
                    document.querySelectorAll('.user-item').forEach(el => el.classList.remove('active-chat'));
                    li.classList.add('active-chat');
                    clickUserItem(user, isOnline);
                };
                li.innerHTML = `
                    <div class="avatar-box" style="background-color: ${isOnline ? '#00a884':'#333'}">${firstLetter}</div>
                    <div class="user-info">
                        <div class="user-name">${user}</div>
                        <div class="user-status"><span class="status-dot ${isOnline ? 'online':''}"></span> ${isOnline ? 'çevrimiçi':'çevrimdışı'}</div>
                    </div>
                `;
                userListUl.appendChild(li);
            });
        });
    </script>
</body>
</html>
"""

def get_real_ip():
    if request.headers.get('X-Forwarded-For'):
        return request.headers.get('X-Forwarded-For').split(',')[0].strip()
    return request.remote_addr

@app.before_request
def block_unauthorized_ips():
    client_ip = get_real_ip()
    if client_ip in ALLOWED_IPS:
        return None
    if DAVET_AYARLARI["aktif_mi"]:
        if datetime.datetime.now() > DAVET_BITIS_ZAMANI:
            return "<h2>🔒 Davet Süresi Doldu!</h2>", 403
        if request.args.get('kod') == DAVET_AYARLARI["davet_kodu"] or session.get('guest_authenticated'):
            session['guest_authenticated'] = True
            session['guest_name'] = DAVET_AYARLARI["arkadas_adi"]
            return None
    return "<h1>🛡️ CYBER-SHIELD FIREWALL BLOCK</h1>", 403

@app.route('/')
def index():
    return render_template_string(HTML_CODE)

@socketio.on('connect')
def handle_connect():
    client_ip = get_real_ip()
    if client_ip in ['176.88.124.30', '127.0.0.1', '::1']:
        final_name = "👑 Yunus (Yönetici)"
    elif client_ip == '178.233.125.196':
        final_name = "⚔️ Kuzify"
    elif client_ip == '176.88.125.232':
        final_name = "⚔️ Hamza"
    elif session.get('guest_authenticated') and DAVET_AYARLARI["aktif_mi"]:
        final_name = session.get('guest_name', 'Misafir')
    else:
        return False
        
    connected_users[request.sid] = final_name
    
    emit('init_client', {'my_name': final_name})
    emit('update_users', list(connected_users.values()), broadcast=True)
    
    chat_history = load_history_from_db()
    emit('load_history', chat_history)

@socketio.on('disconnect')
def handle_disconnect():
    if request.sid in connected_users:
        # Bağlantı koptuğunda eğer yazıyorsa göstergesini temizle
        socketio.emit('typing_status_broadcast', {'username': connected_users[request.sid], 'is_typing': False}, include_self=False)
        del connected_users[request.sid]
    emit('update_users', list(connected_users.values()), broadcast=True)

# ✍️ BACKEND YAZIYOR DURUM AKTARICISI
@socketio.on('typing_status')
def handle_typing_status(data):
    username = connected_users.get(request.sid, 'Anonim')
    is_typing = data.get('is_typing', False)
    # Sinyali yazan kişi dışındaki herkese dağıtıyoruz 🚀
    emit('typing_status_broadcast', {'username': username, 'is_typing': is_typing}, broadcast=True, include_self=False)


@socketio.on('new_message')
def handle_new_message(data):
    username = connected_users.get(request.sid, 'Anonim')
    msg_id = "msg_" + str(uuid.uuid4().hex)[:12]
    text = data.get('text', '')
    self_destruct = data.get('self_destruct', False)
    
    if not self_destruct:
        save_message_to_db(msg_id, username, 'text', text=text)
        
    emit('message_broadcast', {'msg_id': msg_id, 'username': username, 'msg_type': 'text', 'text': text, 'sender_sid': request.sid, 'self_destruct': self_destruct}, broadcast=True)

@socketio.on('file_message')
def handle_file_message(data):
    username = connected_users.get(request.sid, 'Anonim')
    msg_id = "msg_" + str(uuid.uuid4().hex)[:12]
    filename = data.get('filename', '')
    filetype = data.get('filetype', '')
    file_data = data.get('data', '')
    self_destruct = data.get('self_destruct', False)
    
    if not self_destruct:
        save_message_to_db(msg_id, username, 'file', filename=filename, filetype=filetype, media_data=file_data)
        
    emit('message_broadcast', {'msg_id': msg_id, 'username': username, 'msg_type': 'file', 'filename': filename, 'filetype': filetype, 'data': file_data, 'sender_sid': request.sid, 'self_destruct': self_destruct}, broadcast=True)

@socketio.on('voice_message')
def handle_voice_message(data):
    username = connected_users.get(request.sid, 'Anonim')
    msg_id = "msg_" + str(uuid.uuid4().hex)[:12]
    audio_data = data.get('audio', '')
    self_destruct = data.get('self_destruct', False)
    
    if not self_destruct:
        save_message_to_db(msg_id, username, 'voice', media_data=audio_data)
        
    emit('message_broadcast', {'msg_id': msg_id, 'username': username, 'msg_type': 'voice', 'audio': audio_data, 'sender_sid': request.sid, 'self_destruct': self_destruct}, broadcast=True)

@socketio.on('trigger_real_offline_push')
def handle_real_offline_push(data):
    sender_name = connected_users.get(request.sid, 'Yunus')
    target = data.get('target_user')
    send_real_push_notification(target, sender_name)

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5555, debug=True)