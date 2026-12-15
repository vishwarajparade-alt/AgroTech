import json

path = 'backend/data/crop_catalog.json'
with open(path, 'r') as f:
    data = json.load(f)

# Dictionary of disease name keywords to image URLs
disease_images = {
    "sigatoka": "https://upload.wikimedia.org/wikipedia/commons/thumb/f/f9/Black_Sigatoka.jpg/800px-Black_Sigatoka.jpg",
    "bunchy top": "https://upload.wikimedia.org/wikipedia/commons/4/4b/Banana_bunchy_top_virus.jpg",
    "panama wilt": "https://upload.wikimedia.org/wikipedia/commons/thumb/c/cd/Panama_disease_1.jpg/800px-Panama_disease_1.jpg",
    "red rot": "https://upload.wikimedia.org/wikipedia/commons/thumb/9/9e/Red_Rot_of_Sugarcane.jpg/800px-Red_Rot_of_Sugarcane.jpg",
    "smut": "https://upload.wikimedia.org/wikipedia/commons/thumb/f/f3/Ustilago_scitaminea.jpg/800px-Ustilago_scitaminea.jpg",
    "blast": "https://upload.wikimedia.org/wikipedia/commons/thumb/2/23/Magnaporthe_grisea.jpg/800px-Magnaporthe_grisea.jpg",
    "bacterial leaf blight": "https://upload.wikimedia.org/wikipedia/commons/thumb/3/30/Bacterial_blight_of_rice.jpg/800px-Bacterial_blight_of_rice.jpg",
    "yellow mosaic": "https://upload.wikimedia.org/wikipedia/commons/thumb/8/87/Mungbean_yellow_mosaic_virus.jpg/800px-Mungbean_yellow_mosaic_virus.jpg",
    "downy mildew": "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a2/Plasmopara_viticola_1.jpg/800px-Plasmopara_viticola_1.jpg",
    "powdery mildew": "https://upload.wikimedia.org/wikipedia/commons/thumb/c/c5/Powdery_mildew_on_grape.jpg/800px-Powdery_mildew_on_grape.jpg",
    "purple blotch": "https://upload.wikimedia.org/wikipedia/commons/thumb/5/5a/Alternaria_porri.jpg/800px-Alternaria_porri.jpg",
    "bacterial blight": "https://upload.wikimedia.org/wikipedia/commons/thumb/0/07/Xanthomonas_axonopodis.jpg/800px-Xanthomonas_axonopodis.jpg",
    "wilt": "https://upload.wikimedia.org/wikipedia/commons/thumb/7/7b/Fusarium_wilt.jpg/800px-Fusarium_wilt.jpg",
    "blight": "https://upload.wikimedia.org/wikipedia/commons/thumb/c/c4/Tomato_leaf_blight.jpg/800px-Tomato_leaf_blight.jpg",
    "rust": "https://upload.wikimedia.org/wikipedia/commons/thumb/c/cd/Wheat_leaf_rust.jpg/800px-Wheat_leaf_rust.jpg",
    "bollworm": "https://upload.wikimedia.org/wikipedia/commons/thumb/6/64/Cotton_bollworm.jpg/800px-Cotton_bollworm.jpg"
}

count = 0
for crop in data:
    pest_disease = crop.get("pest_disease", {})
    
    # Process diseases
    for disease in pest_disease.get("diseases", []):
        name = disease.get("name", "").casefold()
        for key, url in disease_images.items():
            if key in name and not disease.get("image"):
                disease["image"] = url
                count += 1
                break
                
    # Process pests (sometimes they want pest images too)
    for pest in pest_disease.get("pests", []):
        name = pest.get("name", "").casefold()
        for key, url in disease_images.items():
            if key in name and not pest.get("image"):
                pest["image"] = url
                count += 1
                break

with open(path, 'w') as f:
    json.dump(data, f, indent=2)

print(f"Added images for {count} diseases/pests.")
