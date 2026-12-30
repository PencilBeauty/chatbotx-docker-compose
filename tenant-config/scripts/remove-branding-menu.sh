#!/bin/sh
# Xóa mục "⚡ Built with chatbotx.io" đã lưu trong persistentMenus của các kênh.
# Builder 1.28.0-pencil.2 (BRANDING_ENABLED = false) không thêm mục này nữa,
# nhưng không tự xóa mục đã lưu từ trước. Chạy lại nhiều lần không sao.
# Sau khi chạy: mở cài đặt Messenger trên ChatbotX, bấm Update để Facebook nhận menu mới.
set -e
cd "$(dirname "$0")/../.."
docker compose -p chatbotx exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' <<'SQL'
-- IntegrationMessenger.persistentMenus là jsonb.
update "IntegrationMessenger" set "persistentMenus" = coalesce((
  select jsonb_agg(m order by o) from jsonb_array_elements("persistentMenus") with ordinality t(m, o)
  where m->>'label' is distinct from '⚡ Built with chatbotx.io'), '[]'::jsonb)
where "persistentMenus" @> '[{"label": "⚡ Built with chatbotx.io"}]';
-- IntegrationInstagram.persistentMenus là jsonb[].
update "IntegrationInstagram" set "persistentMenus" = array(
  select m from unnest("persistentMenus") with ordinality t(m, o)
  where m->>'label' is distinct from '⚡ Built with chatbotx.io' order by o)
where exists (select 1 from unnest("persistentMenus") m where m->>'label' = '⚡ Built with chatbotx.io');
-- IntegrationWebchat.persistentMenus là jsonb[].
update "IntegrationWebchat" set "persistentMenus" = array(
  select m from unnest("persistentMenus") with ordinality t(m, o)
  where m->>'label' is distinct from '⚡ Built with chatbotx.io' order by o)
where exists (select 1 from unnest("persistentMenus") m where m->>'label' = '⚡ Built with chatbotx.io');
SQL
