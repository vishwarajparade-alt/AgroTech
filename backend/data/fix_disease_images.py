import json

path = 'backend/data/crop_catalog.json'
with open(path, 'r') as f:
    data = json.load(f)

# Reliable Unsplash URLs for symptoms
IMG_SPOT_BLIGHT = "https://images.unsplash.com/photo-1517454845583-9b213b28b7ac?w=800" # Detailed leaf texture/spots
IMG_WILT_ROT = "https://images.unsplash.com/photo-1587289569720-d33a411516e8?w=800" # Wilted/drying plant
IMG_FUNGUS = "https://images.unsplash.com/photo-1605898863643-4e4ccce21bd4?w=800" # Fungus/mildew
IMG_PEST = "https://images.unsplash.com/photo-1518568740560-333139a27c72?w=800" # Insect on leaf
IMG_VIRUS = "https://images.unsplash.com/photo-1614977645540-7faa3203a703?w=800" # Yellowing/mosaic

def get_image_for_disease(name):
    name = name.casefold()
    if any(x in name for x in ["blight", "spot", "scurf", "anthracnose"]):
        return IMG_SPOT_BLIGHT
    elif any(x in name for x in ["wilt", "rot", "damping"]):
        return IMG_WILT_ROT
    elif any(x in name for x in ["mildew", "smut", "rust", "mold"]):
        return IMG_FUNGUS
    elif any(x in name for x in ["virus", "mosaic", "curl"]):
        return IMG_VIRUS
    else:
        return IMG_SPOT_BLIGHT # fallback

def get_image_for_pest(name):
    return IMG_PEST

count = 0
for crop in data:
    pest_disease = crop.get("pest_disease", {})
    
    # Fix diseases
    for disease in pest_disease.get("diseases", []):
        if "image" in disease and "wikimedia" in disease["image"]:
            disease["image"] = get_image_for_disease(disease.get("name", ""))
            count += 1
            
    # Fix pests
    for pest in pest_disease.get("pests", []):
        if "image" in pest and "wikimedia" in pest["image"]:
            pest["image"] = get_image_for_pest(pest.get("name", ""))
            count += 1

with open(path, 'w') as f:
    json.dump(data, f, indent=2)

print(f"Fixed {count} broken image URLs.")
