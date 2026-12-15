import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any, Literal
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/buyers", tags=["buyers"])


class BuyerChatConnectionManager:
    """Tracks live WebSocket connections for farmer <-> buyer real-time chat."""

    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, payload: Dict[str, Any]):
        dead: List[WebSocket] = []
        for connection in list(self.active_connections):
            try:
                await connection.send_json(payload)
            except Exception:
                dead.append(connection)
        for conn in dead:
            self.disconnect(conn)


ws_manager = BuyerChatConnectionManager()

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
BUYERS_FILE = DATA_DIR / "buyers.json"
NEGOTIATIONS_FILE = DATA_DIR / "crop_negotiations.json"
UPLOADS_DIR = Path(__file__).resolve().parent.parent / "static" / "buyer_uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_BUYERS = [
  {
    "id": "b_loc_1",
    "name": "Sahyadri Agro Traders",
    "type": "local",
    "subtype": "APMC Licensed Commission Agent",
    "category": "Grains & Oilseeds",
    "commodities": ["Soybean", "Wheat", "Gram", "Maize", "Onion"],
    "location": "Nashik APMC Mandi, Yard No. 4",
    "district": "Nashik",
    "state": "Maharashtra",
    "distance": "8 km",
    "offeredRate": "₹4,950 / quintal",
    "rateValue": 4950,
    "unit": "quintal",
    "paymentTerms": "Same-day RTGS / Cash on weighment",
    "minLot": "10 quintals",
    "dailyCapacity": "400 quintals",
    "verified": True,
    "licenseNo": "APMC-NSK-TRD-4482",
    "rating": 4.9,
    "tradesCompleted": 620,
    "phone": "+91 98220 14820",
    "contactPerson": "Suresh Deshmukh",
    "badge": "Top APMC Buyer",
    "description": "Licensed wholesale trader operating in Nashik APMC for over 18 years. Instant spot settlement with transparent electronic weighbridge.",
    "active": True
  },
  {
    "id": "b_loc_2",
    "name": "Kisan Mitra Farmer Producer Co. (FPO)",
    "type": "local",
    "subtype": "Cooperative FPO Aggregator",
    "category": "Pulses & Cereals",
    "commodities": ["Soybean", "Cotton", "Wheat", "Chickpea"],
    "location": "Sinnar Industrial & Agri Hub",
    "district": "Nashik",
    "state": "Maharashtra",
    "distance": "5 km",
    "offeredRate": "₹4,910 / quintal",
    "rateValue": 4910,
    "unit": "quintal",
    "paymentTerms": "Direct DBT Bank Transfer in 24 hours",
    "minLot": "5 quintals",
    "dailyCapacity": "250 quintals",
    "verified": True,
    "licenseNo": "FPO-MH-SIN-092",
    "rating": 4.8,
    "tradesCompleted": 430,
    "phone": "+91 94231 77621",
    "contactPerson": "Rajendra Jagtap",
    "badge": "High Fair Price",
    "description": "Farmer-led collective aggregating quality crops directly from farm gates. No commission deducted for member farmers.",
    "active": True
  },
  {
    "id": "b_loc_3",
    "name": "Deccan Agro Warehousing & Mandi Mart",
    "type": "local",
    "subtype": "Wholesale Mandi Merchant",
    "category": "Cash Crops & Vegetables",
    "commodities": ["Onion", "Tomato", "Pomegranate", "Grapes", "Soybean"],
    "location": "Pune Gultekdi Market Yard",
    "district": "Pune",
    "state": "Maharashtra",
    "distance": "24 km",
    "offeredRate": "₹4,880 / quintal",
    "rateValue": 4880,
    "unit": "quintal",
    "paymentTerms": "Instant NEFT on spot inspection",
    "minLot": "15 quintals",
    "dailyCapacity": "600 quintals",
    "verified": True,
    "licenseNo": "PUN-MY-6619-A",
    "rating": 4.7,
    "tradesCompleted": 890,
    "phone": "+91 97632 89901",
    "contactPerson": "Mahesh Shinde",
    "badge": "Bulk Buyer",
    "description": "Prime wholesale buyer in Pune Gultekdi. Cold storage facility available for bulk lots and perishables.",
    "active": True
  },
  {
    "id": "b_loc_4",
    "name": "Godavari Grain Merchants",
    "type": "local",
    "subtype": "Local Mandi Dealer",
    "category": "Food Grains",
    "commodities": ["Wheat", "Bajra", "Jowar", "Soybean"],
    "location": "Pimpalgaon Baswant APMC",
    "district": "Nashik",
    "state": "Maharashtra",
    "distance": "14 km",
    "offeredRate": "₹4,860 / quintal",
    "rateValue": 4860,
    "unit": "quintal",
    "paymentTerms": "Cash or UPI on dispatch",
    "minLot": "8 quintals",
    "dailyCapacity": "300 quintals",
    "verified": True,
    "licenseNo": "PMP-APMC-304",
    "rating": 4.6,
    "tradesCompleted": 315,
    "phone": "+91 98902 43110",
    "contactPerson": "Anand Borse",
    "badge": "Quick Payout",
    "description": "Reliable local trade center serving Niphad and Pimpalgaon farmers. Provides quick unloading and prompt payments.",
    "active": True
  },
  {
    "id": "b_exp_1",
    "name": "Mahindra Agri & Global Exports Ltd.",
    "type": "export_import",
    "subtype": "International Export House",
    "category": "Export Quality Grains & Horticultural Goods",
    "commodities": ["Soybean", "Grapes", "Pomegranate", "Onion", "Basmati Rice", "Cotton"],
    "location": "JNPT Port Logistics Park, Navi Mumbai & Nashik Cargo Terminal",
    "district": "Mumbai / Nashik",
    "state": "Maharashtra",
    "distance": "Export Hub (45 km)",
    "offeredRate": "₹5,350 / quintal",
    "rateValue": 5350,
    "unit": "quintal",
    "paymentTerms": "Escrow / LC / Direct Bank Transfer within 48 hrs",
    "minLot": "50 quintals",
    "dailyCapacity": "2,000 quintals",
    "verified": True,
    "licenseNo": "APEDA-EXP-2024-MH-981",
    "rating": 4.95,
    "tradesCompleted": 1420,
    "phone": "+91 22 6150 4900",
    "contactPerson": "Dr. Arvind Mehta (Procurement Lead)",
    "badge": "Premium Export Rate",
    "description": "APEDA certified international exporter shipping to Europe, Middle East, and Southeast Asia. Pays premium bonus (+10-15%) for export-grade moisture and pesticide-compliant lots.",
    "active": True
  },
  {
    "id": "b_exp_2",
    "name": "Euro-Gulf Agro Commodities Overseas",
    "type": "export_import",
    "subtype": "Export-Import Corporation",
    "category": "Spices, Fruits & Oilseeds",
    "commodities": ["Onion", "Soybean", "Chilli", "Maize", "Ginger", "Turmeric"],
    "location": "Vashi Agri Export Zone, Navi Mumbai",
    "district": "Thane / Mumbai",
    "state": "Maharashtra",
    "distance": "110 km",
    "offeredRate": "₹5,200 / quintal",
    "rateValue": 5200,
    "unit": "quintal",
    "paymentTerms": "Direct RTGS upon phytosanitary clearance",
    "minLot": "30 quintals",
    "dailyCapacity": "1,200 quintals",
    "verified": True,
    "licenseNo": "IEC-0318029910",
    "rating": 4.85,
    "tradesCompleted": 780,
    "phone": "+91 99201 55670",
    "contactPerson": "Faisal Al-Hashmi / R. Kapoor",
    "badge": "Gulf & EU Demand",
    "description": "Direct supplier to supermarket chains in UAE, Saudi Arabia, and UK. Looking for Grade-A uniform produce with farm traceability.",
    "active": True
  },
  {
    "id": "b_exp_3",
    "name": "Bharat Bio-Foods Export & Processing Corp.",
    "type": "export_import",
    "subtype": "Organic & Certified Export Consolidator",
    "category": "Certified Organic Produce",
    "commodities": ["Organic Soybean", "Cotton", "Wheat", "Millets", "Pulses"],
    "location": "MIDC Agrotech SEZ, Aurangabad / Jalna",
    "district": "Chhatrapati Sambhajinagar",
    "state": "Maharashtra",
    "distance": "120 km",
    "offeredRate": "₹5,400 / quintal",
    "rateValue": 5400,
    "unit": "quintal",
    "paymentTerms": "100% advance contract or payment upon QC release",
    "minLot": "25 quintals",
    "dailyCapacity": "850 quintals",
    "verified": True,
    "licenseNo": "NPOP-ORG-IND-2022-771",
    "rating": 4.9,
    "tradesCompleted": 510,
    "phone": "+91 98234 11200",
    "contactPerson": "Pooja Deshmukh",
    "badge": "Organic Premium",
    "description": "Specialized in NPOP and USDA certified organic commodities. Farm collection trucks available for verified group harvests.",
    "active": True
  },
  {
    "id": "b_exp_4",
    "name": "Indo-Asian Grain & Spice Exporters",
    "type": "export_import",
    "subtype": "Cross-Border Trade Consolidator",
    "category": "Grains & Pulses",
    "commodities": ["Chickpea", "Soybean", "Maize", "Cotton", "Groundnut"],
    "location": "Nagpur Multi-Modal Cargo Hub (MIHAN)",
    "district": "Nagpur",
    "state": "Maharashtra",
    "distance": "Rail Logistics Hub",
    "offeredRate": "₹5,180 / quintal",
    "rateValue": 5180,
    "unit": "quintal",
    "paymentTerms": "Prompt electronic settlement via Mandi Gateway",
    "minLot": "40 quintals",
    "dailyCapacity": "1,500 quintals",
    "verified": True,
    "licenseNo": "APEDA-EX-9923-NGP",
    "rating": 4.75,
    "tradesCompleted": 640,
    "phone": "+91 94220 88910",
    "contactPerson": "Harpreet Singh Sodhi",
    "badge": "Large Volume",
    "description": "Procuring grains for container shipments to Bangladesh, Sri Lanka, and Southeast Asia. Seamless railway container siding connectivity.",
    "active": True
  }
]


def load_buyers() -> List[Dict[str, Any]]:
    if not BUYERS_FILE.exists():
        with open(BUYERS_FILE, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_BUYERS, f, indent=2, ensure_ascii=False)
        return DEFAULT_BUYERS
    try:
        with open(BUYERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return DEFAULT_BUYERS


def load_negotiations() -> Dict[str, Any]:
    if not NEGOTIATIONS_FILE.exists():
        return {}
    try:
        with open(NEGOTIATIONS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_negotiations(data: Dict[str, Any]):
    with open(NEGOTIATIONS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _infer_farmer_name(thread: Dict[str, Any]) -> str:
    if thread.get("farmerName"):
        return thread["farmerName"]
    for msg in reversed(thread.get("messages", [])):
        if msg.get("sender") == "farmer" and msg.get("senderName"):
            return msg["senderName"]
    return f"Farmer ({thread.get('farmerPhone', 'Unknown')})"


def _thread_summary(thread_key: str, thread: Dict[str, Any], buyers_by_id: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    buyer_id = thread.get("buyerId", "")
    buyer = buyers_by_id.get(buyer_id, {})
    messages = thread.get("messages", [])
    last_msg = messages[-1] if messages else None
    return {
        "threadKey": thread_key,
        "buyerId": buyer_id,
        "buyerName": buyer.get("name") or thread.get("buyerName", "Buyer"),
        "buyerLocation": buyer.get("location", ""),
        "buyerOfferedRate": buyer.get("offeredRate", ""),
        "buyerContactPerson": buyer.get("contactPerson", ""),
        "buyerType": buyer.get("type", "local"),
        "farmerPhone": thread.get("farmerPhone", ""),
        "farmerName": _infer_farmer_name(thread),
        "crop": thread.get("crop", ""),
        "quantity": thread.get("quantity", ""),
        "offer": thread.get("offer", {}),
        "messageCount": len(messages),
        "lastMessage": last_msg,
        "updatedAt": (last_msg or {}).get("timestamp", ""),
        "messages": messages,
    }


@router.websocket("/ws")
async def buyer_chat_websocket(websocket: WebSocket):
    """Real-time WebSocket channel connecting Farmer UI and Buyer Portal."""
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep socket alive; ignore heartbeat/ping text frames from clients
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)


@router.get("")
def get_all_buyers(type: Optional[str] = None, commodity: Optional[str] = None):
    """List buyers filtered by dealer type (local or export_import) and commodity."""
    buyers = load_buyers()
    if type and type != "all":
        buyers = [b for b in buyers if b.get("type") == type]
    if commodity:
        c_lower = commodity.lower()
        buyers = [
            b for b in buyers
            if any(c_lower in item.lower() for item in b.get("commodities", []))
            or c_lower in b.get("category", "").lower()
        ]
    return buyers


@router.get("/threads/all")
def get_all_threads(buyer_id: Optional[str] = None):
    """List live farmer <-> buyer negotiation threads for the Buyer Portal inbox."""
    buyers = load_buyers()
    buyers_by_id = {b["id"]: b for b in buyers}
    negs = load_negotiations()
    items = []
    for key, thread in negs.items():
        if buyer_id and buyer_id != "all" and thread.get("buyerId") != buyer_id:
            continue
        items.append(_thread_summary(key, thread, buyers_by_id))
    items.sort(key=lambda t: t.get("updatedAt") or "", reverse=True)
    return items


@router.get("/{buyer_id}")
def get_buyer_details(buyer_id: str):
    buyers = load_buyers()
    buyer = next((b for b in buyers if b["id"] == buyer_id), None)
    if not buyer:
        raise HTTPException(status_code=404, detail="Buyer not found")
    return buyer


@router.get("/{buyer_id}/chat")
def get_buyer_chat(buyer_id: str, farmer_phone: Optional[str] = "9876543210"):
    """Fetch chat history between a specific buyer and the farmer."""
    buyers = load_buyers()
    buyer = next((b for b in buyers if b["id"] == buyer_id), None)
    if not buyer:
        raise HTTPException(status_code=404, detail="Buyer not found")

    negs = load_negotiations()
    thread_key = f"{buyer_id}_{farmer_phone or 'default'}"
    if thread_key not in negs:
        # Initial greeting from buyer
        initial_msg = (
            f"Namaste! This is {buyer.get('contactPerson', 'the procurement desk')} from {buyer['name']}. "
            f"We are actively procuring quality {', '.join(buyer.get('commodities', [])[:3])}. "
            "Please upload your harvest photos/video, estimated quantity, and expected rate to receive our best confirmed quotation."
        )
        negs[thread_key] = {
            "buyerId": buyer_id,
            "buyerName": buyer["name"],
            "farmerPhone": farmer_phone,
            "messages": [
                {
                    "id": "msg_init",
                    "sender": "buyer",
                    "senderName": buyer["name"],
                    "text": initial_msg,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "media": None
                }
            ],
            "offer": {
                "status": "pending",
                "currentPrice": buyer.get("rateValue", 4900),
                "unit": buyer.get("unit", "quintal")
            }
        }
        save_negotiations(negs)

    return negs[thread_key]


class SendMessagePayload(BaseModel):
    farmerPhone: Optional[str] = "9876543210"
    farmerName: Optional[str] = "Farmer"
    crop: Optional[str] = "Soybean"
    quantity: Optional[str] = "50 quintals"
    text: str = Field(min_length=1, max_length=2000)
    proposedPrice: Optional[float] = None


class BuyerReplyPayload(BaseModel):
    farmerPhone: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=2000)
    action: Literal["reply", "counter", "accept"] = "reply"
    counterPrice: Optional[float] = None


@router.post("/{buyer_id}/chat/send")
async def send_chat_message(buyer_id: str, payload: SendMessagePayload):
    """Farmer sends live message or offer to buyer; broadcasts in real time to Buyer Portal."""
    buyers = load_buyers()
    buyer = next((b for b in buyers if b["id"] == buyer_id), None)
    if not buyer:
        raise HTTPException(status_code=404, detail="Buyer not found")

    negs = load_negotiations()
    farmer_phone = payload.farmerPhone or "default"
    thread_key = f"{buyer_id}_{farmer_phone}"
    if thread_key not in negs:
        negs[thread_key] = {
            "buyerId": buyer_id,
            "buyerName": buyer["name"],
            "farmerPhone": farmer_phone,
            "farmerName": payload.farmerName or "Farmer",
            "crop": payload.crop or "",
            "quantity": payload.quantity or "",
            "messages": [],
            "offer": {
                "status": "in_discussion",
                "currentPrice": buyer.get("rateValue", 4900),
                "unit": buyer.get("unit", "quintal")
            }
        }

    thread = negs[thread_key]
    # Keep buyerName anchored to static buyer profile
    thread["buyerName"] = buyer["name"]
    if payload.farmerName:
        thread["farmerName"] = payload.farmerName
    if payload.crop:
        thread["crop"] = payload.crop
    if payload.quantity:
        thread["quantity"] = payload.quantity

    now_iso = datetime.now(timezone.utc).isoformat()
    farmer_msg = {
        "id": f"msg_{uuid.uuid4().hex[:8]}",
        "sender": "farmer",
        "senderName": payload.farmerName or "Farmer",
        "text": payload.text,
        "proposedPrice": payload.proposedPrice,
        "timestamp": now_iso,
        "media": None
    }
    thread["messages"].append(farmer_msg)

    if payload.proposedPrice and payload.proposedPrice > 0:
        thread.setdefault("offer", {})["status"] = "offer_sent"
        thread["offer"]["farmerProposedPrice"] = payload.proposedPrice
    elif thread.get("offer", {}).get("status") == "pending":
        thread.setdefault("offer", {})["status"] = "in_discussion"

    save_negotiations(negs)

    await ws_manager.broadcast({
        "type": "thread_updated",
        "threadKey": thread_key,
        "buyerId": buyer_id,
        "farmerPhone": farmer_phone,
        "thread": thread,
    })

    return thread


@router.post("/{buyer_id}/chat/buyer-reply")
async def send_buyer_reply(buyer_id: str, payload: BuyerReplyPayload):
    """Static buyer replies live from the HTML Buyer Portal; broadcasts to Farmer UI."""
    buyers = load_buyers()
    buyer = next((b for b in buyers if b["id"] == buyer_id), None)
    if not buyer:
        raise HTTPException(status_code=404, detail="Buyer not found")

    negs = load_negotiations()
    thread_key = f"{buyer_id}_{payload.farmerPhone}"
    if thread_key not in negs:
        raise HTTPException(status_code=404, detail="Conversation thread not found")

    thread = negs[thread_key]
    thread["buyerName"] = buyer["name"]
    offer = thread.setdefault("offer", {
        "status": "in_discussion",
        "currentPrice": buyer.get("rateValue", 4900),
        "unit": buyer.get("unit", "quintal"),
    })

    proposed_price = payload.counterPrice if payload.counterPrice and payload.counterPrice > 0 else None

    if payload.action == "accept":
        offer["status"] = "accepted"
        confirmed = proposed_price or offer.get("farmerProposedPrice") or offer.get("counterPrice") or offer.get("currentPrice")
        if confirmed:
            offer["confirmedPrice"] = confirmed
            proposed_price = confirmed
    elif payload.action == "counter" and proposed_price:
        offer["status"] = "counter_offered"
        offer["counterPrice"] = proposed_price
    else:
        if offer.get("status") in ("pending", "media_submitted", "offer_sent"):
            offer["status"] = "in_discussion"

    buyer_msg = {
        "id": f"msg_{uuid.uuid4().hex[:8]}",
        "sender": "buyer",
        "senderName": buyer["name"],
        "contactPerson": buyer.get("contactPerson"),
        "text": payload.text,
        "proposedPrice": proposed_price,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "media": None
    }
    thread["messages"].append(buyer_msg)
    save_negotiations(negs)

    await ws_manager.broadcast({
        "type": "thread_updated",
        "threadKey": thread_key,
        "buyerId": buyer_id,
        "farmerPhone": payload.farmerPhone,
        "thread": thread,
    })

    return thread


@router.post("/{buyer_id}/media")
async def upload_crop_media(
    buyer_id: str,
    file: UploadFile = File(...),
    farmer_phone: str = Form("9876543210"),
    farmer_name: str = Form("Farmer"),
    crop: str = Form("Soybean"),
    quantity: str = Form("50 quintals"),
    note: Optional[str] = Form("")
):
    """Upload photos or videos of crops for live dealer review and negotiation."""
    buyers = load_buyers()
    buyer = next((b for b in buyers if b["id"] == buyer_id), None)
    if not buyer:
        raise HTTPException(status_code=404, detail="Buyer not found")

    ext = Path(file.filename or "media.jpg").suffix.lower()
    if ext not in [".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov", ".webm"]:
        ext = ".jpg"

    unique_filename = f"crop_{buyer_id}_{uuid.uuid4().hex[:8]}{ext}"
    dest_path = UPLOADS_DIR / unique_filename

    with open(dest_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    media_type = "video" if ext in [".mp4", ".mov", ".webm"] else "image"
    media_url = f"/static/buyer_uploads/{unique_filename}"

    negs = load_negotiations()
    thread_key = f"{buyer_id}_{farmer_phone}"
    if thread_key not in negs:
        negs[thread_key] = {
            "buyerId": buyer_id,
            "buyerName": buyer["name"],
            "farmerPhone": farmer_phone,
            "farmerName": farmer_name,
            "crop": crop,
            "quantity": quantity,
            "messages": [],
            "offer": {
                "status": "media_submitted",
                "currentPrice": buyer.get("rateValue", 4900),
                "unit": buyer.get("unit", "quintal")
            }
        }

    thread = negs[thread_key]
    thread["buyerName"] = buyer["name"]
    if farmer_name:
        thread["farmerName"] = farmer_name
    if crop:
        thread["crop"] = crop
    if quantity:
        thread["quantity"] = quantity

    farmer_msg = {
        "id": f"msg_{uuid.uuid4().hex[:8]}",
        "sender": "farmer",
        "senderName": farmer_name,
        "text": note or f"Uploaded {media_type} of {crop} lot ({quantity}) for price quotation and grade evaluation.",
        "media": {
            "type": media_type,
            "url": media_url,
            "filename": file.filename,
            "crop": crop,
            "quantity": quantity
        },
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    thread["messages"].append(farmer_msg)
    if thread.get("offer", {}).get("status") == "pending":
        thread.setdefault("offer", {})["status"] = "media_submitted"

    save_negotiations(negs)

    await ws_manager.broadcast({
        "type": "thread_updated",
        "threadKey": thread_key,
        "buyerId": buyer_id,
        "farmerPhone": farmer_phone,
        "thread": thread,
    })

    return {
        "success": True,
        "mediaUrl": media_url,
        "mediaType": media_type,
        "thread": thread
    }
