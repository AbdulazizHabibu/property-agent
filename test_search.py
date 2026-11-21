import unittest, io, json
from unittest.mock import patch, Mock
from urllib.parse import urlsplit, parse_qs
from agent import search_properties
from property_data import normalize_property, format_price, get_properties

class SearchTests(unittest.TestCase):
    def row(self, **extra):
        return normalize_property(dict(_id='test',address={'area':'Idu'},bedrooms=2,valuation=40000000,status='available',**extra))
    def test_legacy(self):
        r=self.row();self.assertEqual((r['listing_intent'],r['price_period']),('rent','annual'))
    def test_sale_budget_only(self):
        with patch('agent.get_properties',return_value=[self.row(listing_intent='sale',price_period='one_time')]) as fetch:
            self.assertEqual(len(search_properties(listing_intent='sale',max_price=40000000)),1)
            self.assertIsNone(fetch.call_args.kwargs['area'])
            self.assertEqual(fetch.call_args.kwargs['price_period'],'one_time')
    def test_ambiguity(self):
        for filters in ({'max_price':40000000},{'listing_intent':'rent','max_price':40000000}):
            with self.assertRaises(ValueError):search_properties(**filters)
    def test_period_separation(self):
        rows=[self.row(listing_intent='rent',price_period=p) for p in ('monthly','annual')]
        with patch('agent.get_properties',return_value=rows):
            found=search_properties(listing_intent='rent',price_period='monthly',max_price=40000000)
            self.assertEqual(len(found),1);self.assertEqual(found[0]['price_period'],'monthly')
    def test_price_labels(self):
        for intent,period,label in [('sale','one_time','purchase price'),('rent','monthly','/ month'),('rent','annual','/ year')]:
            self.assertIn(label,format_price(self.row(listing_intent=intent,price_period=period)))
    def test_invalid_filters(self):
        for kwargs in ({'listing_intent':'sale','price_period':'annual'},{'bedrooms':True},{'min_price':10,'max_price':1},{'bedrooms':2,'min_bedrooms':1}):
            with self.assertRaises(ValueError):search_properties(**kwargs)
    def test_optional_query(self):
        opener=Mock();opener.open.return_value=io.BytesIO(b'{"success":true,"data":[]}')
        with patch('property_data.get_haven_api_key',return_value='test'),patch('property_data.build_opener',return_value=opener):
            get_properties(listing_intent='sale',max_price=40000000,area=None)
        query=parse_qs(urlsplit(opener.open.call_args.args[0].full_url).query)
        self.assertNotIn('area',query);self.assertNotIn('max_rent',query);self.assertEqual(query['max_price'],['40000000'])

if __name__=='__main__':unittest.main()
