import json, tempfile, unittest, urllib.error
from pathlib import Path
from unittest.mock import patch
import fulfillment as f

SKU="11111111-1111-4111-8111-111111111111"

class DeliveryTest(unittest.TestCase):
    def test_prepare_with_verified_mapping(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"mapping.json"
            path.write_text(json.dumps({"Free Fire|100 almaz":{"sku_id":SKU,"kind":"fixed","expected_price":"1.00","fields":["player_id"],"brand":"free-fire","player_field":"player_id"}}))
            item={"g":"Free Fire","l":"100 almaz","id":"123"}
            with patch.object(f,"MAP_PATH",str(path)),patch.object(f,"MAX_COST","2"),patch.object(f,"call",return_value={"status":"valid","name":"Player"}):
                plan,name=f.prepare(item)
                self.assertEqual(plan["fulfillment_data"],{"player_id":"123"})
                self.assertEqual(name,"Player")
            with patch.object(f,"MAP_PATH",str(path)),patch.object(f,"MAX_COST","1"),patch.object(f,"call") as api:
                with self.assertRaises(ValueError): f.prepare(item)
                api.assert_not_called()
    def test_no_post_when_existing(self):
        plan={"merchant_order_id":"donat-test","sku_id":SKU}
        response={**plan,"status":"fulfilling"}
        with patch.object(f,"call",return_value=response) as api:
            self.assertEqual(f.advance(plan),("waiting",None))
            api.assert_called_once_with("/orders/donat-test")
    def test_new_order_and_delivery(self):
        plan={"merchant_order_id":"donat-test","sku_id":SKU}
        response={**plan,"status":"delivered","delivery":{"artifact_kind":"voucher_code","artifact":{"code":"ABC"}}}
        with patch.object(f,"call",side_effect=[urllib.error.HTTPError("url",404,"",{},None),{},response]) as api:
            self.assertEqual(f.advance(plan),("done","ABC"))
            self.assertEqual(api.call_args_list[1].args,("/orders",plan))
    def test_not_delivered_without_artifact(self):
        plan={"merchant_order_id":"donat-test","sku_id":SKU}
        with patch.object(f,"call",return_value={**plan,"status":"delivered"}):
            self.assertEqual(f.advance(plan),("waiting",None))
if __name__=="__main__":unittest.main()
