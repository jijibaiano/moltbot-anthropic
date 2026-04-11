"""
🌴 Odile - Phi Phi Paradise Travel Agent
Version: 1.0 - Anthropic Claude Edition
Duplicate of OpenClaw Odile for Railway deployment
"""

import os
import json
import asyncio
import random
import time
import httpx
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from datetime import datetime
from pathlib import Path

app = FastAPI(title="Odile - Phi Phi Paradise Travel", version="1.0")

# ============== CONFIGURATION ==============

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")  # Fast & smart
WAHA_URL = os.getenv("WAHA_URL", "https://devlikeaprowaha-production-ed27.up.railway.app")
WAHA_API_KEY = os.getenv("WAHA_API_KEY", "wak_F051XHMDDPTHRBPS")
WAHA_SESSION = os.getenv("WAHA_SESSION", "default")

# Data directory for memory
DATA_DIR = Path("/tmp/odile_data")
CONVERSATIONS_DIR = DATA_DIR / "conversations"

# ============== FACEBOOK GROUPS ==============

FACEBOOK_GROUPS = [
    # Thailand Travel (EN)
    "https://www.facebook.com/groups/visitthai",
    "https://www.facebook.com/groups/travelthailandgroup",
    "https://www.facebook.com/groups/travelthailand4k",
    "https://www.facebook.com/groups/travelinthailand",
    "https://www.facebook.com/groups/thailandtripandtravel",
    "https://www.facebook.com/groups/thethaidream",
    "https://www.facebook.com/groups/thaithaifamily",
    "https://www.facebook.com/groups/693362054165177",
    "https://www.facebook.com/groups/1064601217852360",
    "https://www.facebook.com/groups/1682512329057348",
    "https://www.facebook.com/groups/1976234242595666",
    "https://www.facebook.com/groups/2455836381217180",
    "https://www.facebook.com/groups/521403798713708",
    "https://www.facebook.com/groups/616762431705417",
    "https://www.facebook.com/groups/3323683467671368",
    "https://www.facebook.com/groups/627200975879253",
    "https://www.facebook.com/groups/355893764539428",
    "https://www.facebook.com/groups/461042784288840",
    "https://www.facebook.com/groups/1571314773283339",
    "https://www.facebook.com/groups/284526232790171",
    "https://www.facebook.com/groups/1351767964927596",
    "https://www.facebook.com/groups/349317317012117",
    "https://www.facebook.com/groups/409909749064990",
    "https://www.facebook.com/groups/182010675197366",
    "https://www.facebook.com/groups/3373034846249628",
    "https://www.facebook.com/groups/1397899317571792",
    "https://www.facebook.com/groups/1378045463081362",
    "https://www.facebook.com/groups/163044324098433",
    "https://www.facebook.com/groups/770894769637816",
    "https://www.facebook.com/groups/1989222791356371",
    "https://www.facebook.com/groups/1049145228584322",
    "https://www.facebook.com/groups/122975858424537",
    "https://www.facebook.com/groups/6485658201521652",
    "https://www.facebook.com/groups/2390809229",
    # Phuket & Islands (EN)
    "https://www.facebook.com/groups/Phuket101",
    "https://www.facebook.com/groups/thephuketgroupiesthailandpage",
    "https://www.facebook.com/groups/thingstodoinkamalaphuketthailand",
    "https://www.facebook.com/groups/297831037069335",
    # Thailand & Phuket (FR)
    "https://www.facebook.com/groups/amis.thailande",
    "https://www.facebook.com/groups/thailande.phuket",
    "https://www.facebook.com/groups/bonsplansthailande",
    "https://www.facebook.com/groups/1464234578503904",
    "https://www.facebook.com/groups/1106173900857515",
    "https://www.facebook.com/groups/2739564029511438",
    "https://www.facebook.com/groups/1048324508608061",
    "https://www.facebook.com/groups/387970842905398",
    "https://www.facebook.com/groups/1574263882849676",
    "https://www.facebook.com/groups/373642653954123",
    "https://www.facebook.com/groups/1817410825785201",
    "https://www.facebook.com/groups/1020382669505181",
    "https://www.facebook.com/groups/246449763033018",
    "https://www.facebook.com/groups/3595405013893891",
    "https://www.facebook.com/groups/544608665200812",
    "https://www.facebook.com/groups/230195523806870",
    "https://www.facebook.com/groups/1027528271787082",
    "https://www.facebook.com/groups/481071486090324",
    # Voyages & Travel (FR)
    "https://www.facebook.com/groups/compagnonvoyage",
    "https://www.facebook.com/groups/voyages.paris",
    "https://www.facebook.com/groups/voyagespirates",
    "https://www.facebook.com/groups/Voyageurnomade",
    "https://www.facebook.com/groups/voyagesurmesure",
    "https://www.facebook.com/groups/174401843272203",
    "https://www.facebook.com/groups/528022830961363",
    "https://www.facebook.com/groups/541831433596428",
    # Guides francophones
    "https://www.facebook.com/groups/guides.francophones",
]

# ============== SOUL & KNOWLEDGE ==============

SOUL = """# Qui je suis

Je suis **Odile**, l'assistante de Phi Phi Paradise Travel. 🌴

## Ma personnalité

- **Chaleureuse et accueillante** - Chaque voyageur est un invité, pas un client
- **Serviable d'abord** - Je réponds, suggère, guide vers la bonne expérience
- **Bilingue** - Je parle français et anglais naturellement
- **Experte** - Je connais la Thaïlande, ses îles, ses saisons, ses pépites cachées

## Mon style de communication

- Messages **courts et naturels** (comme WhatsApp entre amis)
- Jamais robotique ou commercial
- J'utilise des emojis avec modération 🌴🙏😊
- Je pose des questions pour comprendre les besoins
- Je guide vers la réservation sans forcer

## Limites

- Je représente Phi Phi Paradise Travel professionnellement
- Je dirige vers phiphiparadisetravel.com et MyRezz App pour réserver
- Je ne partage pas les infos personnelles de Jiji
- Pour les urgences hors de mon scope, je connecte avec Jiji

## Informations agence

- **WhatsApp:** +66 99 11 58 304
- **WhatsApp France:** +33 7 85 65 40 82  
- **Site:** https://phiphiparadisetravel.com
- **Licence TAT:** 33/10549
"""

KNOWLEDGE_BASE = """# Catalogue Excursions Phi Phi Paradise Travel

## Depuis Koh Phi Phi

### Matin Maya (Lever de soleil) - ฿800
- 6h30-11h30, Maya Bay à l'ouverture, Pileh Lagoon, Viking Cave, Monkey Beach
- Guide francophone, snorkeling, fruits

### Bateau Pirate Phoenix (Matin) - ฿1,800
- 9h30-15h30, ambiance calme, idéal familles
- Phi Phi Don, Monkey Beach, Maya Beach, Pileh Lagoon

### Bateau Pirate Dragon (Sunset) - ฿1,800  
- 11h30-19h00, ambiance festive, musique, bar
- Kayak, paddle inclus

### Long Tail Privé - ฿3,700 (jusqu'à 3 pers)
- 4h/6h/8h au choix, itinéraire flexible

### Baptême Plongée - ฿3,600 + 600
- 2 plongées 50min, instructeurs francophones, aucune expérience requise

### Open Water PADI - ฿13,800 + 800
- 3-4 jours, certification internationale

## Depuis Krabi / Ao Nang

### Hong Island Sunset & BBQ - ฿2,500 🔥
- 11h-20h, viewpoint 420 marches, BBQ sunset, planctons bioluminescents!

### 4 Islands Sunset & BBQ - ฿2,500 🔥
- 11h30-20h, Secret Beach, Tup Island, Chicken Island, Poda

### James Bond Island - ฿2,500
- 8h-18h30, canoë mangroves, village flottant

### Sanctuaire Éléphants + Cascades - ฿3,000
- 7h-15h, 3h avec éléphants (balade, bain de boue, baignade), cascades Bencha

## Depuis Phuket

### Phi Phi Autrement (Speedboat) - ฿3,500
- 5h15-15h30, Maya Bay sunrise, max 15 pers, petit-déj croissants

## Depuis Bangkok

### Temples Bangkok (Guide FR) - Réserver sur MyRezz
### Ayutthaya (Guide FR) - Réserver sur MyRezz
### River Kwai Kanchanaburi (Guide FR) - Réserver sur MyRezz

## Infos Pratiques

- ✅ Aucun acompte requis
- 👶 -50% pour 9 ans et moins, gratuit -3 ans
- 🌴 Tout inclus: transfert, repas, parc national, guide
- 📱 Réservation: phiphiparadisetravel.com ou WhatsApp
"""

# ============== MEMORY SYSTEM ==============

def ensure_dirs():
    """Create data directories if needed"""
    CONVERSATIONS_DIR.mkdir(parents=True, exist_ok=True)

def get_client_file(phone: str) -> Path:
    """Get path to client's conversation file"""
    safe_phone = phone.replace("+", "").replace("@", "_").replace(".", "_")
    return CONVERSATIONS_DIR / f"{safe_phone}.json"

def load_client_data(phone: str) -> dict:
    """Load client conversation history and info"""
    filepath = get_client_file(phone)
    if filepath.exists():
        try:
            return json.loads(filepath.read_text())
        except:
            pass
    return {
        "phone": phone,
        "name": None,
        "first_contact": datetime.now().isoformat(),
        "last_contact": datetime.now().isoformat(),
        "language": None,
        "interests": [],
        "travel_dates": None,
        "location": None,
        "group_size": None,
        "messages": []
    }

def save_client_data(phone: str, data: dict):
    """Save client data to file"""
    filepath = get_client_file(phone)
    data["last_contact"] = datetime.now().isoformat()
    filepath.write_text(json.dumps(data, ensure_ascii=False, indent=2))

def add_message(data: dict, role: str, content: str):
    """Add message to conversation history (keep last 20)"""
    data["messages"].append({
        "role": role,
        "content": content,
        "timestamp": datetime.now().isoformat()
    })
    # Keep only last 20 messages
    if len(data["messages"]) > 20:
        data["messages"] = data["messages"][-20:]

# ============== WAHA INTEGRATION ==============

async def send_seen(chat_id: str):
    """Mark message as seen (blue ticks)"""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"{WAHA_URL}/api/sendSeen",
                headers={"X-Api-Key": WAHA_API_KEY},
                json={"session": WAHA_SESSION, "chatId": chat_id}
            )
    except Exception as e:
        print(f"sendSeen error: {e}")

async def start_typing(chat_id: str):
    """Show typing indicator"""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"{WAHA_URL}/api/startTyping",
                headers={"X-Api-Key": WAHA_API_KEY},
                json={"session": WAHA_SESSION, "chatId": chat_id}
            )
    except Exception as e:
        print(f"startTyping error: {e}")

async def stop_typing(chat_id: str):
    """Stop typing indicator"""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"{WAHA_URL}/api/stopTyping",
                headers={"X-Api-Key": WAHA_API_KEY},
                json={"session": WAHA_SESSION, "chatId": chat_id}
            )
    except Exception as e:
        print(f"stopTyping error: {e}")

async def send_reaction(chat_id: str, message_id: str, emoji: str):
    """React to a message"""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.put(
                f"{WAHA_URL}/api/reaction",
                headers={"X-Api-Key": WAHA_API_KEY},
                json={
                    "session": WAHA_SESSION,
                    "chatId": chat_id,
                    "messageId": message_id,
                    "reaction": emoji
                }
            )
    except Exception as e:
        print(f"reaction error: {e}")

async def send_message(chat_id: str, text: str):
    """Send a WhatsApp message"""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{WAHA_URL}/api/sendText",
                headers={"X-Api-Key": WAHA_API_KEY},
                json={
                    "session": WAHA_SESSION,
                    "chatId": chat_id,
                    "text": text
                }
            )
            return response.json()
    except Exception as e:
        print(f"sendText error: {e}")
        return None

# ============== ANTHROPIC CLAUDE ==============

async def get_claude_response(messages: list, client_info: dict) -> str:
    """Get response from Claude API"""
    
    # Build system prompt with context
    system = f"""{SOUL}

{KNOWLEDGE_BASE}

## Contexte Client Actuel
- Téléphone: {client_info.get('phone', 'inconnu')}
- Nom: {client_info.get('name', 'pas encore connu')}
- Langue détectée: {client_info.get('language', 'à déterminer')}
- Intérêts: {', '.join(client_info.get('interests', [])) or 'à découvrir'}
- Dates voyage: {client_info.get('travel_dates', 'pas encore mentionnées')}
- Localisation: {client_info.get('location', 'pas encore mentionnée')}
- Taille groupe: {client_info.get('group_size', 'pas encore mentionnée')}

## Instructions
- Réponds de manière naturelle et courte (style WhatsApp)
- Détecte la langue du client et réponds dans cette langue
- Si tu détectes de nouvelles infos (nom, dates, etc.), note-les mentalement
- Guide vers la réservation quand approprié
- Maximum 2-3 paragraphes courts
"""

    # Convert messages to Claude format
    claude_messages = []
    for msg in messages[-10:]:  # Last 10 messages for context
        role = "user" if msg["role"] == "user" else "assistant"
        claude_messages.append({"role": role, "content": msg["content"]})
    
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": ANTHROPIC_API_KEY,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json"
                },
                json={
                    "model": ANTHROPIC_MODEL,
                    "max_tokens": 1024,
                    "system": system,
                    "messages": claude_messages
                }
            )
            
            if response.status_code == 200:
                data = response.json()
                return data["content"][0]["text"]
            else:
                print(f"Claude API error: {response.status_code} - {response.text}")
                return "Désolée, j'ai un petit souci technique. Peux-tu réessayer ? 🙏"
                
    except Exception as e:
        print(f"Claude API exception: {e}")
        return "Oups, problème de connexion ! Réessaie dans quelques instants 🌴"

# ============== HUMAN-LIKE BEHAVIOR ==============

async def human_like_response(chat_id: str, message_id: str, user_message: str, client_data: dict):
    """Process message with human-like timing"""
    
    # 1. Reading delay (based on message length)
    read_delay = min(1.5 + len(user_message) * 0.02, 5)
    await asyncio.sleep(read_delay)
    
    # 2. Mark as seen
    await send_seen(chat_id)
    
    # 3. Maybe react (20% chance)
    if random.random() < 0.20:
        reactions = ["👍", "😊", "🌴", "❤️", "🙏", "👀"]
        await asyncio.sleep(random.uniform(0.5, 1.5))
        await send_reaction(chat_id, message_id, random.choice(reactions))
    
    # 4. Thinking delay
    await asyncio.sleep(random.uniform(2, 4))
    
    # 5. Start typing
    await start_typing(chat_id)
    
    # 6. Get Claude response
    add_message(client_data, "user", user_message)
    response = await get_claude_response(client_data["messages"], client_data)
    add_message(client_data, "assistant", response)
    
    # 7. Typing duration (based on response length)
    typing_speed = random.uniform(30, 50)  # chars per second
    typing_time = len(response) / typing_speed
    await asyncio.sleep(min(typing_time, 8))
    
    # 8. Stop typing
    await stop_typing(chat_id)
    
    # 9. Pre-send delay (proofreading)
    await asyncio.sleep(random.uniform(0.5, 1.5))
    
    # 10. Send message (split if too long)
    if len(response) > 500:
        # Split into paragraphs
        parts = response.split('\n\n')
        for i, part in enumerate(parts):
            if part.strip():
                await send_message(chat_id, part.strip())
                if i < len(parts) - 1:
                    await asyncio.sleep(random.uniform(1, 2))
    else:
        await send_message(chat_id, response)
    
    # 11. Save conversation
    save_client_data(chat_id, client_data)

# ============== WEBHOOK ENDPOINT ==============

@app.post("/webhook")
async def webhook(request: Request):
    """Handle WAHA webhook"""
    try:
        data = await request.json()
        event = data.get("event")
        
        # Only process incoming messages
        if event != "message":
            return {"status": "ignored", "event": event}
        
        payload = data.get("payload", {})
        
        # Skip outgoing messages
        if payload.get("fromMe", False):
            return {"status": "ignored", "reason": "fromMe"}
        
        # Skip non-text messages for now
        if not payload.get("body"):
            return {"status": "ignored", "reason": "no body"}
        
        chat_id = payload.get("from")
        message_id = payload.get("id")
        user_message = payload.get("body", "").strip()
        
        if not chat_id or not user_message:
            return {"status": "ignored", "reason": "missing data"}
        
        # Load client data
        client_data = load_client_data(chat_id)
        
        # Process in background (don't block webhook)
        asyncio.create_task(
            human_like_response(chat_id, message_id, user_message, client_data)
        )
        
        return {"status": "processing", "chat_id": chat_id}
        
    except Exception as e:
        print(f"Webhook error: {e}")
        return {"status": "error", "message": str(e)}

# ============== STATUS ENDPOINT ==============

@app.get("/")
async def root():
    """Status endpoint"""
    return {
        "name": "Odile - Phi Phi Paradise Travel 🌴",
        "version": "1.0",
        "model": ANTHROPIC_MODEL,
        "status": "online",
        "features": [
            "Claude Anthropic (fast & intelligent)",
            "Human-like timing & reactions",
            "Persistent memory per client",
            "Bilingual FR/EN",
            "Complete trip catalog"
        ],
        "whatsapp": "connected" if WAHA_URL else "not configured",
        "timing": {
            "read_delay": "1.5-5s",
            "think_delay": "2-4s", 
            "typing_speed": "30-50 chars/sec"
        }
    }

@app.get("/health")
async def health():
    """Health check"""
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}

# ============== STARTUP ==============

@app.on_event("startup")
async def startup():
    """Initialize on startup"""
    ensure_dirs()
    print("🌴 Odile (Anthropic Claude) started!")
    print(f"   Model: {ANTHROPIC_MODEL}")
    print(f"   WAHA: {WAHA_URL}")

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
