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
    overrides = {
        "jowar": "Sorghum",
        "bajra": "Pearl millet",
        "capsicum": "Bell pepper",
        "brinjal": "Eggplant",
        "bottle gourd": "Calabash",
        "bitter gourd": "Bitter melon",
        "custard apple": "Sugar-apple",
        "dragon fruit": "Pitaya",
        "gram": "Chickpea",
        "green peas": "Pea",
        "mustard / rapeseed": "Rapeseed",
        "green chilli": "Chili pepper",
    }
    
    query = overrides.get(search_term.lower(), search_term)
    query_encoded = urllib.parse.quote(query.replace(" ", "_"))
    
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{query_encoded}"
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'AgroTechAI/1.0'})
        time.sleep(0.5) # avoid 429
        with urllib.request.urlopen(req) as response:
            res_data = json.loads(response.read().decode())
            if "thumbnail" in res_data:
                img_url = res_data["thumbnail"]["source"]
                img_url = re.sub(r'/\d+px-', '/800px-', img_url)
                return img_url
    except Exception as e:
        print(f"Failed for {query}: {e}")
    return None

count = 0
for crop in data:
    if "wikipedia.org" not in crop.get("image", ""):
        name = crop.get("name", "")
        base_name = name.split(" (")[0].strip()
        
        img_url = get_wiki_image(base_name)
        if img_url:
            crop["image"] = img_url
            count += 1
            print(f"Fixed {base_name}: {img_url}")
        else:
            print(f"Still failed {base_name}")

with open(path, 'w') as f:
    json.dump(data, f, indent=2)

print(f"Successfully updated images for {count} crops.")
