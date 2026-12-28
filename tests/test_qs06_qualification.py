"""QS06 synthetic public valuation/authenticated READ and shared quota tests."""
from decimal import Decimal as D
from unittest import TestCase
from unittest.mock import Mock
from kucoin.client import KuCoin
from kucoin.config import Settings
from kucoin.execution_transport import ClassicOrderPort
from kucoin.transport import ClassicRest, Quotas, Credentials, Unavailable
from shared_qualification import PublicPOL, ObservedRate, POL_SOURCE
from test_kucoin_price_manager import Clock, Rest


class ReviewTests(TestCase):
    def setUp(self):
        self.clock=Clock()
        self.public=Rest(self.clock)
        self.client=KuCoin(Settings(freshness=15),rest=self.public,clock=self.clock,wall=self.clock)

    def test_pol_public_depth_bound_expiry_and_failure(self):
        mark=PublicPOL(self.client,D(".5"))
        self.public.overrides["POL-USDT"]={"asks":[["30.000","0.1"],["31.000","0.4"]]}
        self.assertTrue(mark.refresh())
        self.assertEqual((mark.get().maximum_rate,mark.get().source,mark.get().quality),(D(31),POL_SOURCE,"bounded"))
        self.assertEqual(set(self.public.calls),{("symbol","POL-USDT"),("depth","POL-USDT")})
        self.clock.now+=15
        with self.assertRaises(ValueError):mark.get()
        self.public.overrides["POL-USDT"]={"asks":[["30.000","0.1"]]}
        self.assertFalse(mark.refresh())
        with self.assertRaises(ValueError):mark.get()

    def test_pol_public_read_never_order_or_private_fee(self):
        creds=Credentials("fixture-key","fixture-secret","fixture-pass")
        with self.assertRaises(ValueError):ClassicOrderPort(Settings(),creds,lambda:True,symbols={"POL-USDT"})
        rest=ClassicRest(Settings(),creds)
        with self.assertRaises(Unavailable):rest.request("fees","POL-USDT")
        with self.assertRaises(ValueError):PublicPOL(KuCoin(Settings(),rest=rest),D(".5"))

    def test_authenticated_fee_observations_expiry_tax_and_identity_shape(self):
        rest=Mock()
        rest.credentials=Credentials("fixture-key","fixture-secret","fixture-pass")
        valid={"symbol":"ORBS-USDT","takerFeeRate":"0.001","makerFeeRate":"0.001"}
        rest.request.return_value=[valid]
        obs=ObservedRate(KuCoin(Settings(),rest=rest,clock=self.clock),"1")
        self.assertTrue(obs.refresh())
        self.assertEqual(obs.get()[0],D(".001"))
        rest.request.assert_called_once_with("fees","ORBS-USDT")
        self.clock.now+=60
        with self.assertRaises(ValueError):obs.get()
        rest.request.return_value=[valid|{"buyTaxRate":".01"}]
        self.assertFalse(obs.refresh())
        rest.request.return_value=[valid|{"symbol":"METIS-USDT"}]
        self.assertFalse(obs.refresh())

    def test_shared_rate_limit_cooldown_and_post_connect_revocation(self):
        quotas=Quotas()
        conn=Mock()
        response=conn.getresponse.return_value
        response.status=429
        response.read.return_value=b'{"code":"429000"}'
        response.getheader.return_value=None
        a=ClassicRest(Settings(),clock=self.clock,wall=self.clock,connection=Mock(return_value=conn),quotas=quotas)
        b=ClassicRest(Settings(),clock=self.clock,wall=self.clock,connection=Mock(return_value=conn),quotas=quotas)
        with self.assertRaises(Unavailable):a.request("depth","POL-USDT")
        with self.assertRaisesRegex(Unavailable,"cooling down"):b.request("depth","ORBS-USDT")
        b.connection.assert_not_called()
        self.clock.now+=30
        conn.connect.side_effect=lambda:setattr(self.clock,"now",self.clock.now+6)
        until=self.clock()+5
        with self.assertRaises(Unavailable):
            b._request("POST","/fixture","private",{},before_send=lambda:self.clock()<until)
        self.assertEqual(conn.request.call_count,1)
