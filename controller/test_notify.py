import unittest
from notify import report, resolve_ids, utf16len

PACK = [
    {"emoji":"🟣","custom_emoji_id":"111"},
    {"emoji":"🟠","custom_emoji_id":"222"},
    {"emoji":"🔴","custom_emoji_id":"333"},
]

class Reports(unittest.TestCase):
    def test_mapping_by_color(self):
        self.assertEqual(resolve_ids(PACK), {"Epic":"111","Legendary":"222","Mythic":"333"})
    def test_ambiguous_mapping(self):
        self.assertEqual(resolve_ids([dict(x, emoji="🎁") for x in PACK]), {})
        self.assertEqual(resolve_ids(PACK,"Mythic,Epic,Legendary")["Epic"],"222")
        self.assertEqual(resolve_ids(PACK,"Epic,Epic,Mythic")["Epic"],"111")
    def test_claim_report(self):
        env = {"TEST_RESULT":"success","CLAIM_RESULT":"success","REWARD_STATUS":"claimed","REWARD_NAME":"Legendary Secret Cache"}
        text, entities = report(env,PACK)
        self.assertIn("Legendary Secret Cache",text)
        self.assertEqual(entities[0]["custom_emoji_id"],"222")
        raw = text.encode("utf-16-le")
        pos = entities[0]["offset"]*2
        self.assertEqual(raw[pos:pos+entities[0]["length"]*2].decode("utf-16-le"),"🟠")
        self.assertEqual(utf16len("✅🟠"),3)
    def test_quantity_reward(self):
        text, entities = report({"TEST_RESULT":"success","CLAIM_RESULT":"success","REWARD_STATUS":"claimed","REWARD_NAME":"2× Epic Secret Cache"},PACK)
        self.assertIn("2× Epic Secret Cache",text)
        self.assertEqual(entities[0]["custom_emoji_id"],"111")
    def test_unknown_reward(self):
        text, entities = report({"TEST_RESULT":"success","CLAIM_RESULT":"success","REWARD_STATUS":"claimed","REWARD_NAME":"Daily Gift"},PACK)
        self.assertIn("название не определено",text)
        self.assertEqual(entities,[])
    def test_reminder_never_claims_success(self):
        text, entities = report({"TEST_RESULT":"success","REMINDER_ONLY":"true","CLAIM_RESULT":"skipped"},PACK)
        self.assertIn("Автоматическое получение приостановлено",text)
        self.assertIn("вручную",text)
        self.assertIn("не подтверждено",text)
        self.assertEqual(entities,[])
    def test_preview_and_failure(self):
        text, entities = report({"TEST_RESULT":"success","TEST_ONLY":"true"},PACK)
        self.assertEqual(len(entities),3)
        self.assertIn("Запросов к магазину не было",text)
        text, entities = report({"TEST_RESULT":"success","CLAIM_RESULT":"failure"},PACK)
        self.assertIn("Сбор не подтверждён",text)
        self.assertEqual(entities,[])

if __name__ == "__main__":
    unittest.main()
