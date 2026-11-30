# How Pencil Nails prices a set

Read from the prod price list (`GET https://pencilnails.com/api/v1/public/offering-variants`, tenant `75b3169d-54da-4b54-b531-3a06996ba54e`) on 2026-11-30: 112 items, all ACTIVE, none linked to a bookable service (`service_id` is null). The agent reads the same list through `list_prices`. Nonprod has about 24 items, several of them junk (for example "French 160k" and "Cắt tóc nữ" under nails), so do not infer pricing rules from nonprod.

## A set is priced in layers

| Layer | ERP category | Main items (full set) |
|---|---|---|
| 1. Remove old nails (only if the guest has some) | Nail Care | Phá gel 30k, Phá Gel Ít 20k, Phá móng úp 40k, Phá móng đắp 50k |
| 2. Prep | Nail Care | Cắt da tạo form tay 30k, chân 40k; Sửa dũa form 10k |
| 3. Color base (pick one) | Nail Care | Sơn Gel 100k, Sơn Thạch 120k, Sơn Nhũ Flash 120k, Sơn Mắt mèo 150k |
| 3b. Strengthen natural nails (optional) | Nail Care | Cứng móng tạo cầu ngắn 50k, vừa 65k, dài 80k |
| 4. Length (extensions only) | Nail Tip | Úp móng gel 120k, Úp móng dài 200k, Đắp gel móng thật 180k, Nối móng đắp gel 250k, Dual Form 250k, Phụ thu đắp móng dài 100k; Refill úp 80k, gel 150k; Gắn nailbox keo 50k, gel 80k |
| 5. Decoration | Design | see below |
| Other | Pedicure, Chăm Sóc Mi | Chà gót 150k, Uốn mi 200k |

Most layers also have a single-nail item ("lẻ ngón"): Sơn Gel Lẻ 12k, Sơn Thạch Lẻ 15k, Úp móng gel lẻ ngón 15k, Đắp gel lẻ ngón 20-30k, Cứng móng lẻ ngón 10k, Sơn Mắt Mèo lẻ ngón 15k.

Words: "úp móng" = a pre-shaped tip glued or gelled onto the natural nail, one way to extend. "Đắp" = building length with gel or acrylic on a form. "Nailbox" = a ready-made press-on set.

## Decoration (Design, 73 items) comes in two kinds

- Full-set effects, priced once: Tráng Gương/French/Ombre Full 100k (long nails 150k), Mắt Mèo Design full bộ 80k, Nailbox 280k or 400k.
- Decoration amounts with the price in the item name: Vẽ design 5k up to 150k, Đính đá 3k or 5k, charm or đá khối 10-30k, Nặn hoa nổi 20-40k, Sticker 5-30k, French 10k, Mắt mèo design 8k. Staff use them as one amount for the decoration of the whole set, picked by how much decoration there is ("Vẽ 40", "Nơ 50"), not as a per-nail price. A few are per nail in practice (single stones), but staff quote the total.

## Estimate formula used by the agent (SCRUM-401)

Staff quote the design straight away and do not ask about length first:

```
tạm tính = color base + full-set effects + decoration (one amount for the set)
         + length, when the set clearly needs extensions or the guest says so (extension item for that length),
           or cứng móng when the guest keeps long natural nails
note line (not in the total) = "from" prices of the extras not added: cắt da, úp/nối, cứng móng, phá gel / phá móng cũ
```

Product decision (2026-12-01): extras always show as a note line so the guest sees them, but only a likely extension goes into the total. Staff quotes sometimes leave length out even for long nails (see the first case below), so a length line in the total can make the bot's tạm tính higher than a staff quote.

Ground truth from staff replies on Messenger:
- 2026-11-16, long almond cat-eye ombre photo, "Mẫu này bnhiu á shop" → "thạch ombre 220, mắt mèo trong 80, tổng 300". That is Sơn Thạch 120k + Tráng Gương/French/Ombre Full 100k + Mắt Mèo Design full bộ 80k. No length line, although the nails in the photo are long.
- 2026-11-16, natural medium-length cat-eye photo, "mẫu này k úp móng giá bn" → "cứng móng 50, mắt mèo 150" (200k). The guest named natural nails, so staff added cứng móng; cat eye was the color itself (Sơn Mắt mèo 150k).

- 2026-09-21, two Pencil posts, "2 bộ này bnhiu á shop": white pearl set → "Mắt mèo 150, French nhũ 120, Nơ 50, tổng 320"; brown star-and-dots set → "Mắt mèo 150, Vẽ 40, tổng 190". The bot first read both as plain gel + ombre (200k each) and left decoration out of the total; cat eye is the most common base and decoration is always in the total.

Cat eye has two prices: as the color base (Sơn Mắt mèo 150k) or as a layer over another base (Mắt Mèo Design full bộ 80k, "mắt mèo trong").

"Cứng móng tạo cầu" = a hard builder gel overlay with an apex on natural nails, so they hold their length and shape (ngắn 50k, vừa 65k, dài 80k). Cuticle care (cắt da) is not added to photo quotes. Feet use the foot items (Cứng Móng Chân 50k, Cắt da tạo form chân 40k).

The agent asks Image Reader specifically for the color base, French, ombre, glitter and decoration, because a generic "describe this photo" read a cat-eye shimmer as ombre.

## Gaps in the ERP data

- Price items carry no layer field. The layer is inferred from the category plus the name, and a few items have no category (Sticker 15k, OMBRE 15 FULL).
- Duplicates and near-duplicates exist (two "Đắp gel lẻ ngón" at 20k and 30k; "Ombre" 10k vs "OMBRE 15"). A per-item note for staff, or a layer field, would make the estimate deterministic.
- Price items are not linked to the bookable services (Tay/Chân, Móng thật/giả, Sơn gel/Design), so a booking cannot carry the estimated items.
