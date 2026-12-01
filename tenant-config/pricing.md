# How Pencil Nails prices a set

Read from the prod price list (`GET https://pencilnails.com/api/v1/public/offering-variants`, tenant `75b3169d-54da-4b54-b531-3a06996ba54e`) on 2026-11-30: 112 items, all ACTIVE, none linked to a bookable service (`service_id` is null). The agent reads the same list through `list_prices`. Nonprod has about 24 items, several of them junk (for example "French 160k" and "Cắt tóc nữ" under nails), so do not infer pricing rules from nonprod.

## The salon's printed menu (source of truth for how prices apply)

The printed Pencil Nails menu has three groups, each with its own unit:

| Group | Unit | Items |
|---|---|---|
| Nail Care | per set | Sạch da - chỉnh form tay 30, chân 40, nam 50; Phá Gel 30; Phá móng úp 40; Phá móng đắp 50; Cứng móng tạo cầu 50-80 (by length); **Sơn Gel 100, Sơn Gel Thạch 120, Sơn Gel Nhũ Flash 120, Sơn Gel Mắt mèo 150**; Chà gót chuyên sâu 150 |
| Nail Art | **per nail** | Vẽ Design 5-50; Vẽ Gel trong suốt 10; Vẽ Gel tráng gương 10-20; Vẽ loang / Vân đá 10-30; Mắt mèo không nền 5; **French / Ombre / Tráng gương 10**; Dán Sticker 5-30; Đính Charm, đá, phụ kiện 5-30; Ẩn phụ kiện 15-20; In gấm 20; Sơn trên 2 màu (+) 10; Nặn thú nổi 30-70 |
| Nail Extension | per set | Úp móng Gel 120; Refill móng úp 80; Nối móng đắp Gel 250; Dual Form 250; Đắp Gel móng thật 180; Refill móng Gel 150 |

The four colors are all gel polish: Sơn Gel is the plain opaque one, used whenever the base is not jelly (Thạch), flash glitter (Nhũ Flash) or cat eye (Mắt mèo).

The ERP price list (`list_prices`, 112 items) holds the same prices with other names and units mixed in: set items for nail art exist ("Tráng Gương/French/Ombre Full" 100 = 10 per nail x 10, "Mắt Mèo Design full bộ" 80), per-nail tiers are separate items ("Vẽ design 5k" ... "Vẽ design 150"), and some per-nail items do not say so ("Ombre" 10k, "French" 10k).

## How the bot prices a photo (SCRUM-401)

The model only reports what it sees; erp-mcp does the pricing, so the same inputs always give the same price.

1. Image Reader is asked a fixed question (in the agent prompt) that names every technique `estimate_price` can price, with how to recognise it: the color base (plain, jelly, flash, cat eye), and each effect on top with how many of the visible nails have it and how much work (simple / medium / detailed). A whole-nail mirror or pearl sheen is always an effect, never the base (chrome powder goes over a cured color). A tip can combine french with ombre, chrome or glitter. A collage of several sets gets a question instead of a price.
2. The agent calls `estimate_price` with those answers. Extensions only when the guest said so: a photo cannot show natural vs extended nails.
3. erp-mcp (`services/erp-mcp/src/estimate.mjs`, config `price-menu.json`) maps each option to ERP price items by name and reads their prices live from the ERP:
   - color base and extensions: one set item;
   - each effect: per-nail price x nails, where nails = visible count scaled to a set of 10 (`round(nails / visible x 10)`); 10 nails uses the full-set item when one exists;
   - range techniques (Vẽ design 5-50, stones 5-30, 3D 20-70 …): the level picks a low-high band from the printed menu, so the total is a range;
   - a technique is counted once: an effect with the same technique as the base (cat eye over a cat-eye base) is dropped and reported in `ignored`.
4. The reply shows each line, "tạm tính khoảng" min-max, and one note line (not in the total) with cắt da, úp, cứng móng and phá gel prices.

Adding a technique = one entry in `price-menu.json` (ERP item names per level) plus its name in the Image Reader question. Prices come from the ERP, so a price change needs no code change.

Prices are read from the prod ERP (`ERP_PRICES_BASE_URL`, `ERP_PRICES_TENANT_ID` in docker-compose) while bookings still use nonprod, because nonprod has a small junk price list. Drop the two variables once prod has the booking endpoints.

## Measured quality

20 photos with staff quotes (`core-ai/tmp/pricing-cases/cases.xlsx`, not in git: guest photos), compared without the extension line:
- base color right in 18/20;
- staff price inside the bot's range ±50k in 13/19 (the first prompt-only version: 3/19).

Live on Messenger: clear single sets (pearl cat eye, French, cat eye) match staff within ±50k. Faint effects in the same tone as the base (ombre or cat eye on pink, french ombre) are still missed, and the same photo can price differently on two runs (sealed stars: 185-255 then 430-470): Haiku's reading of subtle effects is not stable. Staff labels are noisy too (±30-50k: "Thạch ombre 250" vs menu 220).

## Ground truth: staff quotes

Labels for 20 photos are in `core-ai/tmp/pricing-cases/cases.xlsx` (not in git: guest photos). Every staff quote fits the formula:
- "Thạch 120, Ombre 100, Mắt mèo 80, Tráng gương 100 = 400": jelly base + three effects on all 10 nails (10, 8 and 10 per nail).
- "Úp 120, Thạch 120, Mèo 16, Ombre 40, Sao + chấm bi 40 = 336": extension + jelly + cat eye on 2 nails + ombre on 4 nails + art on a few nails.
- "Mắt mèo 150, Design 240 = 390": cat-eye base + drawings summed over the nails.
- Staff almost never quote Sơn Gel 100: most photos guests send are jelly or cat eye. Cuticle care is not added (one old quote did). Whether a long set is extended is not always visible: staff added Úp 120 to 8 of 20 photos.

"Cứng móng tạo cầu" = a hard builder gel overlay with an apex on natural nails, so they hold their length and shape. Feet use the foot items.

## Gaps in the ERP data

- Price items carry no layer field. The layer is inferred from the category plus the name, and a few items have no category (Sticker 15k, OMBRE 15 FULL).
- Duplicates and near-duplicates exist (two "Đắp gel lẻ ngón" at 20k and 30k; "Ombre" 10k vs "OMBRE 15"). A per-item note for staff, or a layer field, would make the estimate deterministic.
- Price items are not linked to the bookable services (Tay/Chân, Móng thật/giả, Sơn gel/Design), so a booking cannot carry the estimated items.
