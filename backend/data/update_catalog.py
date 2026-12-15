import json

path = 'backend/data/crop_catalog.json'
with open(path, 'r') as f:
    data = json.load(f)

for crop in data:
    cid = crop.get("id")
    if cid == "wheat":
        crop["image"] = "https://images.unsplash.com/photo-1574323347407-f5e1ad6d400b?w=800"
        crop["origin"] = "Originates from the Fertile Crescent. Extensively grown across North and Central India (Punjab, Haryana, MP, UP)."
        crop["market_scope"] = "High staple demand globally. Excellent market stability due to Government MSP procurement."
        for d in crop.get("pest_disease", {}).get("diseases", []):
            if "Rust" in d.get("name", ""):
                d["image"] = "https://upload.wikimedia.org/wikipedia/commons/thumb/c/cd/Wheat_leaf_rust.jpg/800px-Wheat_leaf_rust.jpg"

    elif cid == "tomato":
        crop["image"] = "https://images.unsplash.com/photo-1592924357228-91a4daadcfea?w=800"
        crop["origin"] = "Originates from South America (Andes). Widely cultivated across all states in India, notably Maharashtra and AP."
        crop["market_scope"] = "Constant year-round demand. Highly profitable but subject to seasonal price volatility."
        for d in crop.get("pest_disease", {}).get("diseases", []):
            if "Blight" in d.get("name", ""):
                d["image"] = "https://upload.wikimedia.org/wikipedia/commons/thumb/c/c4/Tomato_leaf_blight.jpg/800px-Tomato_leaf_blight.jpg"
    
    elif cid == "cotton":
        crop["image"] = "https://images.unsplash.com/photo-1588614917639-6535541e2474?w=800"
        crop["origin"] = "Native to the Americas and Africa. India is the largest producer globally (Maharashtra, Gujarat, Telangana)."
        crop["market_scope"] = "Major cash crop driving the textile industry. Excellent commercial potential with export demand."
        for p in crop.get("pest_disease", {}).get("pests", []):
            if "Bollworm" in p.get("name", ""):
                p["image"] = "https://upload.wikimedia.org/wikipedia/commons/thumb/6/64/Cotton_bollworm.jpg/800px-Cotton_bollworm.jpg"
                
    elif cid == "onion":
        crop["image"] = "https://images.unsplash.com/photo-1620574387735-3624d75b2dbc?w=800"
        crop["origin"] = "Originates from Central Asia. Maharashtra (Nashik) is the largest producing hub in India."
        crop["market_scope"] = "Essential kitchen staple with massive export potential. High profitability with proper storage (Kanda Chawl)."

    elif cid == "mango":
        crop["image"] = "https://images.unsplash.com/photo-1601493700631-2b16ec4b4716?w=800"
        crop["origin"] = "Native to South Asia. Grown across India, with famous varieties like Alphonso from Maharashtra (Konkan)."
        crop["market_scope"] = "The 'King of Fruits'. Massive domestic and international export market. High value crop for long-term farming."
        for d in crop.get("pest_disease", {}).get("diseases", []):
            if "Powdery" in d.get("name", ""):
                d["image"] = "https://upload.wikimedia.org/wikipedia/commons/thumb/e/ef/Powdery_mildew_on_mango.jpg/800px-Powdery_mildew_on_mango.jpg"

with open(path, 'w') as f:
    json.dump(data, f, indent=2)

print("Updated crop_catalog.json successfully")
