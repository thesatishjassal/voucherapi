from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from sqlalchemy.orm import Session
from openpyxl import load_workbook
from typing import List
from fastapi import Form
from app.models.products import Products
import io
import csv
from database import SessionLocal
from app.schema.products import ProductsResponse, ProductsCreate
from app.controllers.products import upload_products
import os

router = APIRouter()

# ---------- DB Dependency ----------
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ---------- Utility Cleaners ----------
def clean_value(val):
    """Convert empty/invalid to None, preserve 'N/A'."""
    if val is None:
        return None
    val_str = str(val).replace("\xa0", " ").strip()  # remove non-breaking spaces
    if val_str == "" or val_str.lower() in ["none", "null", "-", "na"]:
        return None
    if val_str.lower() == "n/a":
        return "N/A"
    return val_str


def clean_numeric(val, default=0.0):
    """Convert to float safely."""
    if val is None:
        return default
    val_str = str(val).replace("\xa0", " ").strip()
    if val_str == "" or val_str.lower() in ["n/a", "na", "none", "-"]:
        return None
    val_str = (
        val_str.replace("₹", "")
        .replace("$", "")
        .replace("€", "")
        .replace("£", "")
        .strip()
    )
    try:
        return float(val_str)
    except ValueError:
        return default


def clean_int(val, default=0):
    """Convert to int safely."""
    if val is None:
        return default
    val_str = str(val).replace("\xa0", " ").strip()
    if val_str == "" or val_str.lower() in ["n/a", "na", "none", "-"]:
        return default
    try:
        return int(float(val_str))
    except ValueError:
        return default


def clean_bool(val):
    """Convert Excel bool-like values to True/False."""
    if val is None:
        return True  # default True
    val_str = str(val).replace("\xa0", " ").strip().lower()
    if val_str in ["true", "yes", "1", "y"]:
        return True
    if val_str in ["false", "no", "0", "n"]:
        return False
    return True  # fallback default


# ---------- Main Import Route ----------
@router.post("/import-products/", response_model=List[ProductsResponse])
async def import_products(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """
    Imports products from Excel into DB using header-based column mapping.
    Expected headers:
    itemcode, itemname, description, brand, watt, color, cct, beamangle, cri, lumens,
    price, quantity, unit, rackcode, size, cutoutdia, category, subcategory,
    in_display, model, reorderqty
    """

    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(status_code=400, detail="Invalid file format. Please upload an Excel file.")

    try:
        # Save temporary Excel file
        contents = await file.read()
        temp_file_path = "temp_import.xlsx"
        with open(temp_file_path, "wb") as f:
            f.write(contents)

        workbook = load_workbook(filename=temp_file_path, data_only=True)
        sheet = workbook.active

        # Get headers (lowercase, stripped)
        headers = [str(cell.value).strip().lower() if cell.value else "" for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
        print("🧾 Excel Headers:", headers)

        products_list = []

        for idx, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if all(cell is None for cell in row):
                continue

            row_data = dict(zip(headers, row))

            product_data_dict = {
                "itemcode": clean_value(row_data.get("itemcode")),
                "itemname": clean_value(row_data.get("itemname")),
                "description": clean_value(row_data.get("description")),
                "brand": clean_value(row_data.get("brand")),
                "watt": clean_value(row_data.get("watt")),
                "color": clean_value(row_data.get("color")),
                "cct": clean_value(row_data.get("cct")),
                "beamangle": clean_value(row_data.get("beamangle")),
                "cri": clean_value(row_data.get("cri")),
                "lumens": clean_value(row_data.get("lumens")),
                "price": clean_numeric(row_data.get("price"), 0.0),
                "quantity": clean_int(row_data.get("quantity"), 0),
                "unit": clean_value(row_data.get("unit")),
                "rackcode": clean_value(row_data.get("rackcode")),
                "size": clean_value(row_data.get("size")),
                "cutoutdia": clean_value(row_data.get("cutoutdia")),
                "category": clean_value(row_data.get("category")),
                "subcategory": clean_value(row_data.get("subcategory")),
                "in_display": clean_bool(row_data.get("in_display")),
                "model": clean_value(row_data.get("model")),
                "reorderqty": clean_int(row_data.get("reorderqty"), 10),
            }

            # Skip rows missing required fields
            if not product_data_dict["itemcode"] or not product_data_dict["itemname"]:
                print(f"⚠️ Skipped row {idx}: Missing itemcode or itemname")
                continue

            # Debug for first 3 rows
            if idx <= 4:
                print(f"Row {idx} processed:", product_data_dict)

            products_list.append(ProductsCreate(**product_data_dict))

        os.remove(temp_file_path)

        if not products_list:
            raise HTTPException(status_code=400, detail="No valid product data found in the file.")

        created_products = upload_products(products_list, db)
        return created_products

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing file: {str(e)}")


# =========================================================
# UPDATE PRICES FROM EXCEL / CSV
# File needs 2 columns (header row): itemcode | price
# apply=false -> preview only, nothing saved
# apply=true  -> prices saved in products table
# =========================================================
CODE_HEADERS = ["itemcode", "item code", "item_code", "code", "sku"]
PRICE_HEADERS = ["price", "regular price", "mrp", "new price", "rate"]


def clean_code(val):
    """' r0110-gb ' -> 'R0110-GB' (removes all spaces, uppercase)"""
    v = clean_value(val)
    return "".join(v.split()).upper() if v else None


def read_price_file(filename: str, contents: bytes):
    """Returns list of rows (lists) from .xlsx or .csv"""
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        wb = load_workbook(filename=io.BytesIO(contents), data_only=True, read_only=True)
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    if name.endswith(".csv"):
        return list(csv.reader(io.StringIO(contents.decode("utf-8-sig", errors="replace"))))
    raise HTTPException(status_code=400, detail="Only .xlsx or .csv files are allowed")


@router.post("/update-prices-excel/")
async def update_prices_excel(
    file: UploadFile = File(...),
    apply: bool = Form(False),
    db: Session = Depends(get_db),
):
    rows = read_price_file(file.filename or "", await file.read())

    # Find header row (first 10 rows) and the itemcode / price columns
    code_col = price_col = header_row = None
    for i, row in enumerate(rows[:10]):
        heads = [" ".join(str(c or "").replace("_", " ").split()).lower() for c in row]
        c = next((j for j, h in enumerate(heads) if h in CODE_HEADERS), None)
        p = next((j for j, h in enumerate(heads) if h in PRICE_HEADERS), None)
        if c is not None and p is not None:
            header_row, code_col, price_col = i, c, p
            break
    if header_row is None:
        raise HTTPException(status_code=400, detail="File must have 'itemcode' and 'price' columns")

    # Read prices from file
    file_prices, skipped = {}, []
    for idx, row in enumerate(rows[header_row + 1:], start=header_row + 2):
        code = clean_code(row[code_col] if code_col < len(row) else None)
        if not code:
            continue
        raw = row[price_col] if price_col < len(row) else None
        price = clean_numeric(str(raw).replace(",", "") if raw is not None else None, None)
        if price is None or price < 0:
            skipped.append({"row": idx, "itemcode": code, "reason": f"invalid price: {raw}"})
            continue
        file_prices[code] = price

    if not file_prices:
        raise HTTPException(status_code=400, detail="No item codes with prices found in the file")

    # Match with products table
    by_code = {}
    for product in db.query(Products).all():
        key = clean_code(product.itemcode)
        if key:
            by_code.setdefault(key, []).append(product)

    changes, same_codes = [], []
    for code, new_price in file_prices.items():
        for product in by_code.get(code, []):
            if product.price == new_price:
                same_codes.append(product.itemcode)
                continue
            changes.append({
                "itemcode": product.itemcode,
                "itemname": product.itemname,
                "category": product.category,
                "old_price": product.price,
                "new_price": new_price,
            })
            if apply:
                product.price = new_price

    not_found = sorted(code for code in file_prices if code not in by_code)

    if apply and changes:
        try:
            db.commit()
            print(f"✅ Price update: {len(changes)} products updated from {file.filename}")
        except Exception as e:
            db.rollback()
            raise HTTPException(status_code=500, detail=f"Price update failed: {str(e)}")
    else:
        db.rollback()

    return {
        "applied": bool(apply),
        "message": (f"{len(changes)} products updated" if apply
                    else f"PREVIEW: {len(changes)} products will be updated. Nothing saved yet."),
        "summary": {
            "total_in_file": len(file_prices),
            "updated": len(changes),            # price changed (or will change in preview)
            "already_same_price": len(same_codes),
            "not_found_in_database": len(not_found),
            "skipped_invalid_price": len(skipped),
        },
        "updated_items": changes,               # itemcode, itemname, category, old_price, new_price
        "same_price_codes": sorted(same_codes),
        "not_found_codes": not_found,
        "skipped_rows": skipped,
    }