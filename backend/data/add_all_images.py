import json

path = 'backend/data/crop_catalog.json'
with open(path, 'r') as f:
    data = json.load(f)

# Mapping of crop IDs to Unsplash/Wikimedia image URLs
image_map = {
    "wheat": "https://images.unsplash.com/photo-1574323347407-f5e1ad6d400b?w=800",
    "rice": "https://images.unsplash.com/photo-1536625737227-92a1fc042e7e?w=800",
    "maize": "https://images.unsplash.com/photo-1550828520-4cb496926fc9?w=800",
    "jowar": "https://images.unsplash.com/photo-1586282391129-76a6df230234?w=800",
    "bajra": "https://images.unsplash.com/photo-1628189872584-7e0407d4b4a1?w=800",
    "soybean": "https://images.unsplash.com/photo-1599839619722-39751411ea63?w=800",
    "cotton": "https://images.unsplash.com/photo-1588614917639-6535541e2474?w=800",
    "sugarcane": "https://images.unsplash.com/photo-1590680655452-f418579fc267?w=800",
    "groundnut": "https://images.unsplash.com/photo-1599839575945-886ec5510bba?w=800",
    "pigeon_pea": "https://images.unsplash.com/photo-1610419350616-e5ce76246f49?w=800",
    "chickpea": "https://images.unsplash.com/photo-1587049352847-4d40243be126?w=800",
    "mustard": "https://images.unsplash.com/photo-1620573966551-512c1c1fce17?w=800",
    "sunflower": "https://images.unsplash.com/photo-1553755322-56baa43a31d7?w=800",
    "tomato": "https://images.unsplash.com/photo-1592924357228-91a4daadcfea?w=800",
    "onion": "https://images.unsplash.com/photo-1620574387735-3624d75b2dbc?w=800",
    "potato": "https://images.unsplash.com/photo-1518977676601-b53f82aba655?w=800",
    "chilli": "https://images.unsplash.com/photo-1588078693892-7104b2b2b1a8?w=800",
    "brinjal": "https://images.unsplash.com/photo-1621258933230-0118fb4839fa?w=800",
    "cabbage": "https://images.unsplash.com/photo-1596162954151-cd9d311397b9?w=800",
    "cauliflower": "https://images.unsplash.com/photo-1568584711075-3d021a7c3ca3?w=800",
    "okra": "https://images.unsplash.com/photo-1604928141064-207cea6f5722?w=800",
    "bottle_gourd": "https://images.unsplash.com/photo-1623910271031-641dc94d4850?w=800",
    "bitter_gourd": "https://images.unsplash.com/photo-1624838634599-ea9a0a09e0a0?w=800",
    "cucumber": "https://images.unsplash.com/photo-1604977042946-1eecc30f269e?w=800",
    "mango": "https://images.unsplash.com/photo-1601493700631-2b16ec4b4716?w=800",
    "banana": "https://images.unsplash.com/photo-1528825871115-3581a5387919?w=800",
    "pomegranate": "https://images.unsplash.com/photo-1615655513233-a8a252eb44e0?w=800",
    "grapes": "https://images.unsplash.com/photo-1596369062322-a9b0a7ddb381?w=800",
    "orange": "https://images.unsplash.com/photo-1557800636-894a64c1696f?w=800",
    "guava": "https://images.unsplash.com/photo-1601493700870-fb467978ec45?w=800",
    "papaya": "https://images.unsplash.com/photo-1617114919297-3c8ddb01f599?w=800",
    "watermelon": "https://images.unsplash.com/photo-1589984662646-e7b2e4962f18?w=800",
    "custard_apple": "https://images.unsplash.com/photo-1588614917639-6535541e2474?w=800", # generic crop
    "dragon_fruit": "https://images.unsplash.com/photo-1623910271031-641dc94d4850?w=800", # generic crop
}

for crop in data:
    cid = crop.get("id")
    if cid in image_map:
        crop["image"] = image_map[cid]
    elif not crop.get("image"):
        # fallback generic farm image
        crop["image"] = "https://images.unsplash.com/photo-1588614917639-6535541e2474?w=800"

with open(path, 'w') as f:
    json.dump(data, f, indent=2)

print(f"Added images for {len(data)} crops.")
