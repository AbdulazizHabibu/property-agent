import io,json,unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace as Item
from urllib.error import HTTPError
from enquiries import read_enquiries,EnquiryAPIError
from staff_agent import answer_staff,execute_enquiry_tool,TOOL
from chat_once import SEARCH_TOOL

class EnquiryTests(unittest.TestCase):
 def fetch(self,payload):
  opener=Mock();opener.open.return_value=io.BytesIO(json.dumps(payload).encode());return opener
 def test_read_and_privacy(self):
  op=self.fetch({'success':True,'data':[{'_id':'1','message':'Question','status':'new','password':'secret','email':'private','account':{'token':'secret'}}]})
  with patch('enquiries.get_haven_api_key',return_value='test'),patch('enquiries.build_opener',return_value=op):
   result=read_enquiries(status='new',search='Name & text')
  self.assertEqual(result['enquiries'],[{'_id':'1','message':'Question','status':'new'}])
  request=op.open.call_args.args[0];self.assertEqual(request.method,'GET');self.assertIn('Name+%26+text',request.full_url)
 def test_empty(self):
  with patch('enquiries.get_haven_api_key',return_value='test'),patch('enquiries.build_opener',return_value=self.fetch({'success':True,'data':[]})):
   self.assertEqual(read_enquiries()['enquiries'],[])
 def test_denied(self):
  op=Mock();op.open.side_effect=HTTPError('url',403,'private',{},None)
  with patch('enquiries.get_haven_api_key',return_value='test'),patch('enquiries.build_opener',return_value=op):
   with self.assertRaises(EnquiryAPIError):read_enquiries()
 def test_dispatch_and_separation(self):
  self.assertNotEqual(TOOL['name'],SEARCH_TOOL['name'])
  self.assertIn('error',execute_enquiry_tool(Item(name='update_enquiry',arguments='{}')))
 def test_history(self):
  c=Mock();call=Item(type='function_call',name='read_enquiries',arguments='{}',call_id='1')
  c.responses.create.side_effect=[Item(status='completed',output=[call],output_text=''),Item(status='completed',output=[],output_text='No enquiries returned.')]
  history=[]
  with patch('staff_agent.read_enquiries',return_value={'enquiries':[]}):
   self.assertEqual(answer_staff(c,'Show enquiries',history),'No enquiries returned.')
  self.assertTrue(history);self.assertEqual(c.responses.create.call_args.kwargs['tool_choice'],'auto')

if __name__=='__main__':unittest.main()
