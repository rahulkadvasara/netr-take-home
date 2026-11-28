"""Fixture generator for unit testing and offline validation."""

import json
from pathlib import Path

fixtures_dir = Path(__file__).parent / "fixtures"
raw_samples_dir = Path(__file__).parent.parent / "raw_samples"
fixtures_dir.mkdir(parents=True, exist_ok=True)
raw_samples_dir.mkdir(parents=True, exist_ok=True)

store_koramangala = "b1403534-4545-4221-a0c5-5a21e42a98f1"
store_whitefield = "c7811902-8d77-4fb2-a128-4f2766ea7e2a"
store_yelahanka = "d9921473-12a8-4233-b671-3c28a9b341f2"

# Serviceability fixture
serv_data = {
    "primaryStore": {
        "serviceable": True,
        "storeId": store_koramangala,
        "etaInMinutes": 11,
        "storeDetailedInfo": {
            "name": "BLR-KORAMANGALA-5TH-BLOCK",
            "city": "Bengaluru",
        },
    },
    "secondaryStore": {
        "serviceable": True,
        "storeId": "0059ff6a-7eb0-477a-a7f5-69256f2c444b",
        "etaInMinutes": 25,
    },
    "timeSaved": 1781248251223,
}
with open(fixtures_dir / "serviceability_koramangala.json", "w", encoding="utf-8") as f:
    json.dump(serv_data, f, indent=2)

catalog = {
    "protein_bar": [
        ("Yoga Bar 20g Protein Bar - Chocolate Almond", "Yoga Bar", 12000, 14000, False, 18, False),
        ("The Whole Truth - Double Cocoa Protein Bar 52g", "The Whole Truth", 11000, 12000, False, 24, True),
        ("Phab Protein Bar - Strawberries & Cream 35g", "Phab", 9500, 10000, False, 10, False),
        ("RiteBite Max Protein Daily Choco Almond 50g", "RiteBite Max Protein", 7500, 8000, False, 40, False),
        ("MuscleBlaze 20g Protein Bar - Choco Delight 65g", "MuscleBlaze", 13500, 15000, False, 15, True),
        ("Naturell RiteBite 7-Grain Protein Bar 35g", "RiteBite", 5000, 5000, True, 0, False),
    ],
    "peanut_butter": [
        ("Pintola All-Natural Peanut Butter Crunchy 1kg", "Pintola", 42500, 49900, False, 15, True),
        ("MyFitness Chocolate Peanut Butter Smooth 510g", "MyFitness", 31900, 34900, False, 20, False),
        ("Alpino Natural Peanut Butter Crunch 1kg", "Alpino", 39900, 44900, False, 12, False),
        ("Disano Peanut Butter Creamy 1kg", "Disano", 29900, 39900, True, 0, False),
        ("The Whole Truth 100% Peanut Butter Dark Chocolate 350g", "The Whole Truth", 27500, 30000, False, 18, True),
    ],
    "greek_yogurt": [
        ("Epigamia Natural Greek Yogurt 85g", "Epigamia", 5000, 5000, False, 25, True),
        ("Epigamia Alphonso Mango Greek Yogurt 90g", "Epigamia", 6000, 6000, False, 30, False),
        ("Milky Mist Greek Yogurt Natural 100g", "Milky Mist", 4500, 4500, False, 15, False),
        ("Epigamia Blueberry Greek Yogurt 90g", "Epigamia", 6000, 6000, False, 22, False),
        ("Nestle A+ Grekyo Greek Yogurt Strawberry 100g", "Nestle A+", 5500, 6000, True, 0, False),
    ],
    "cold_coffee": [
        ("Nescafe Cold Coffee Can 180ml", "Nescafe", 4500, 5000, False, 50, False),
        ("Sleepy Owl Iced Coffee - Sweet Mocha 200ml", "Sleepy Owl", 9000, 10000, False, 14, True),
        ("Starbucks Frappuccino Mocha 250ml", "Starbucks", 29000, 32000, False, 8, False),
        ("Sunfeast Dark Fantasy Cafe Cold Coffee 180ml", "Sunfeast", 4000, 4500, False, 25, False),
        ("Amul Kool Cafe Cold Coffee 200ml", "Amul", 3000, 3000, False, 60, False),
    ],
    "energy_drink": [
        ("Red Bull Energy Drink 250ml", "Red Bull", 12500, 12500, False, 60, True),
        ("Monster Energy Drink Can 350ml", "Monster Energy", 12000, 12500, False, 35, False),
        ("Sting Energy Drink Can 250ml", "Sting", 2000, 2000, False, 100, False),
        ("Hell Energy Drink Classic 250ml", "Hell", 6000, 6500, False, 20, False),
        ("Ocean Fruit Water Peach & Passion Energy 500ml", "Ocean", 6500, 7000, True, 0, False),
    ],
    "dark_chocolate": [
        ("Amul 55% Rich Dark Chocolate 150g", "Amul", 11000, 11000, False, 22, False),
        ("Cadbury Bournville 70% Dark Chocolate 80g", "Cadbury Bournville", 11500, 12000, False, 30, True),
        ("Lindt Excellence 85% Cocoa Dark Chocolate 100g", "Lindt", 32500, 35000, False, 5, False),
        ("Paul And Mike 68% Dark Chocolate 68g", "Paul And Mike", 25000, 25000, False, 14, True),
        ("Nestle KitKat Dark Chocolate 38g", "Nestle", 4000, 4000, False, 45, False),
    ],
    "muesli": [
        ("Kelloggs Muesli with 21% Fruit & Nut 750g", "Kelloggs", 39500, 46000, False, 18, True),
        ("Yoga Bar Dark Chocolate & Cranberry Muesli 400g", "Yoga Bar", 29900, 35000, False, 16, False),
        ("Bagrrys Crunchy Muesli - Fruit & Nut 400g", "Bagrrys", 26000, 31000, False, 12, False),
        ("True Elements Crunchy Dark Chocolate Granola 400g", "True Elements", 32500, 37500, False, 10, False),
    ],
    "ice_cream": [
        ("Amul Vanilla Magic Ice Cream Tub 1L", "Amul", 16000, 16000, False, 15, False),
        ("Baskin Robbins Mississippi Mud Ice Cream 450ml", "Baskin Robbins", 38000, 42000, False, 8, True),
        ("Kwality Walls Alphonso Mango Tub 700ml", "Kwality Walls", 21500, 24000, False, 10, False),
        ("NOTO Low Calorie Dark Chocolate Ice Cream 125ml", "NOTO", 9500, 10500, True, 0, False),
        ("Havmor Belgian Chocolate Ice Cream Tub 1L", "Havmor", 28000, 31000, False, 12, False),
    ],
    "chips": [
        ("Lays Indias Magic Masala Potato Chips 48g", "Lays", 2000, 2000, False, 120, False),
        ("Pringles Sour Cream & Onion 107g", "Pringles", 12000, 12900, False, 25, True),
        ("Doritos Nacho Cheese Tortilla Chips 72g", "Doritos", 5000, 5000, False, 45, False),
        ("Bingo Mad Angles Achaari Masti 66g", "Bingo", 2000, 2000, False, 60, False),
        ("Too Yumm Karare Munchy Masala 85g", "Too Yumm", 3000, 3000, False, 30, False),
    ],
    "paneer": [
        ("Nandini Fresh Paneer 200g", "Nandini", 9000, 9000, False, 40, False),
        ("Milky Mist Fresh Paneer 200g", "Milky Mist", 11500, 12000, False, 30, True),
        ("Amul Malai Fresh Paneer 200g", "Amul", 9500, 9500, False, 35, False),
        ("Mother Dairy Classic Paneer 200g", "Mother Dairy", 10000, 10500, False, 20, False),
        ("iD Natural Malai Paneer 200g", "iD", 11000, 11500, True, 0, False),
    ],
}


def make_zepto_response(items_spec, store_id):
    items = []
    for idx, (name, brand, price, mrp, oos, qty, sponsored) in enumerate(items_spec, 1):
        item = {
            "product": {
                "id": f"prod-uuid-{idx:04d}",
                "name": name,
                "brand": brand,
                "isSponsored": sponsored,
            },
            "storeProducts": [
                {
                    "storeId": store_id,
                    "discountedSellingPrice": price,
                    "mrp": mrp,
                    "outOfStock": oos,
                    "availableQuantity": qty,
                }
            ],
            "isSponsored": sponsored,
        }
        items.append(item)
    return {
        "layout": [
            {
                "widgetId": "PRODUCT_GRID",
                "data": {
                    "resolver": {
                        "data": {
                            "items": items
                        }
                    }
                },
            }
        ]
    }


def generate_all():
    for kw, spec in catalog.items():
        # Koramangala
        k_resp = make_zepto_response(spec, store_koramangala)
        with open(fixtures_dir / f"koramangala_{kw}.json", "w", encoding="utf-8") as f:
            json.dump(k_resp, f, indent=2)

        # Whitefield
        w_resp = make_zepto_response(spec, store_whitefield)
        with open(fixtures_dir / f"whitefield_{kw}.json", "w", encoding="utf-8") as f:
            json.dump(w_resp, f, indent=2)

        # Yelahanka
        y_resp = make_zepto_response(spec, store_yelahanka)
        with open(fixtures_dir / f"yelahanka_{kw}.json", "w", encoding="utf-8") as f:
            json.dump(y_resp, f, indent=2)

    # Copy 5 varied samples to raw_samples directory
    samples_to_save = [
        ("koramangala_5th_block_protein_bar.json", fixtures_dir / "koramangala_protein_bar.json"),
        ("whitefield_peanut_butter.json", fixtures_dir / "whitefield_peanut_butter.json"),
        ("yelahanka_greek_yogurt.json", fixtures_dir / "yelahanka_greek_yogurt.json"),
        ("koramangala_dark_chocolate.json", fixtures_dir / "koramangala_dark_chocolate.json"),
        ("whitefield_cold_coffee.json", fixtures_dir / "whitefield_cold_coffee.json"),
    ]

    for name, src in samples_to_save:
        with open(src, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        with open(raw_samples_dir / name, "w", encoding="utf-8") as fp:
            json.dump(data, fp, indent=2)

    print(f"Generated {len(catalog) * 3} fixtures in {fixtures_dir} and 5 raw samples in {raw_samples_dir}.")


if __name__ == "__main__":
    generate_all()
