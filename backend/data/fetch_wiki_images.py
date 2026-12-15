import json
import urllib.request
import re
import time

path = 'backend/data/crop_catalog.json'
with open(path, 'r') as f:
    data = json.load(f)

def get_wiki_image(search_term):
    # Clean up the search term
    search_term = re.sub(r'\(.*?\)', '', search_term).strip()
    # Handle specific overrides for better Wikipedia matches
    overrides = {
        "jowar": "Sorghum",
        "bajra": "Pearl millet",
        "pigeon pea": "Pigeon pea",
        "green peas": "Pea",
        "capsicum": "Bell pepper",
        "brinjal": "Eggplant",
        "bottle gourd": "Calabash",
        "bitter gourd": "Bitter melon",
        "custard apple": "Sugar-apple",
        "dragon fruit": "Pitaya",
        "gram": "Chickpea",
        "bengal gram": "Chickpea"
    }
    
    query = overrides.get(search_term.lower(), search_term)
    query_encoded = urllib.parse.quote(query.replace(" ", "_"))
    
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{query_encoded}"
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'AgroTechAI/1.0'})
        with urllib.request.urlopen(req) as response:
            res_data = json.loads(response.read().decode())
            if "thumbnail" in res_data:
                # get original or high-res thumbnail
                img_url = res_data["thumbnail"]["source"]
                # Replace sizing to get a wider/larger image, usually it's something like /320px-
                img_url = re.sub(r'/\d+px-', '/800px-', img_url)
                return img_url
    except Exception as e:
        print(f"Failed for {query}: {e}")
    return None

count = 0
for crop in data:
    name = crop.get("name", "")
    # Use English base name if available
    base_name = name.split(" (")[0].strip()
    
    img_url = get_wiki_image(base_name)
    if img_url:
        crop["image"] = img_url
        count += 1
        print(f"Found image for {base_name}: {img_url}")
    else:
        # Fallback to a super reliable Unsplash agriculture image if Wiki fails
        # This one is a generic green crop field that is known to work
        crop["image"] = "https://images.unsplash.com/photo-1500382017468-9049fed747ef?w=800"

with open(path, 'w') as f:
    json.dump(data, f, indent=2)

print(f"Successfully updated images for {count} crops using Wikipedia.")
