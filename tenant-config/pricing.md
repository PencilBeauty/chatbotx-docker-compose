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

## Estimate formula (SCRUM-401)

```
tạm tính = color base (one set item)
         + for each nail-art effect: price per nail x nails it is on (10 = every nail; use the full-set item when one exists)
         + extension set item, when the nails look clearly extended or the guest says so (default Úp móng Gel 120)
note line (not in the total) = "from" prices of extras not added: sạch da, extensions, cứng móng, phá gel / phá móng
```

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
