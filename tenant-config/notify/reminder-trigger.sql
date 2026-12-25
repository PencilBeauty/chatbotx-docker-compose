CREATE OR REPLACE FUNCTION pencil_clear_cho_nv() RETURNS trigger AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM "Message" b
    WHERE b."conversationId" = NEW."conversationId"
      AND b."senderType" = 'bot'
      AND b.text IS NOT DISTINCT FROM NEW.text
      AND b."createdAt" > NEW."createdAt" - interval '60 seconds'
  ) THEN
    DELETE FROM "ContactCustomField" c
    USING "ContactInbox" ci
    WHERE ci.id = NEW."contactInboxId"
      AND c."contactId" = ci."contactId"
      AND c."customFieldId" = 11832000000000001;
  END IF;
  RETURN NULL;
END
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS pencil_clear_cho_nv ON "Message";
CREATE TRIGGER pencil_clear_cho_nv AFTER INSERT ON "Message"
FOR EACH ROW WHEN (NEW."senderType" = 'user')
EXECUTE FUNCTION pencil_clear_cho_nv();
