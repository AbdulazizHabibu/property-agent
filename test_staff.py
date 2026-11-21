import unittest,json
from unittest.mock import patch
from types import SimpleNamespace as Item
from staff_api import prepare_action, StaffAPIError
from staff_agent import execute_staff_tool, TOOLS

class StaffTests(unittest.TestCase):
 def call(self,name,args):return Item(name=name,arguments=json.dumps(args))
 def test_scope_tools(self):self.assertEqual(len(TOOLS),8)
 def test_no_review_no_write(self):
  with patch('staff_agent.perform_action') as write:
   result,_=execute_staff_tool(self.call('update_enquiry_status',{'enquiry_id':'abc','status':'contacted'}))
   self.assertIn('error',result);write.assert_not_called()
 def test_cancelled(self):
  with patch('staff_agent.perform_action') as write:
   result,_=execute_staff_tool(self.call('update_enquiry_status',{'enquiry_id':'abc','status':'contacted'}),lambda r:False)
   self.assertTrue(result['cancelled']);write.assert_not_called()
 def test_approved_exact_payload(self):
  with patch('staff_agent.perform_action',return_value={'success':True}) as write:
   seen=[]
   result,attempted=execute_staff_tool(self.call('create_follow_up_draft',{'enquiry_id':'abc','subject':'Hello','message':'Would you like a viewing?'}),lambda r:seen.append(r) or True)
   self.assertTrue(result['success']);self.assertTrue(attempted)
   self.assertEqual(write.call_args.args[0],('POST','/drafts',seen[0]['body']))
 def test_write_failure_counts(self):
  with patch('staff_agent.perform_action',side_effect=StaffAPIError('Uncertain outcome')):
   result,attempted=execute_staff_tool(self.call('update_enquiry_status',{'enquiry_id':'abc','status':'contacted'}),lambda r:True)
   self.assertTrue(attempted);self.assertIn('error',result)
 def test_repeat_blocked(self):
  with patch('staff_agent.perform_action') as write:
   result,_=execute_staff_tool(self.call('update_enquiry_status',{'enquiry_id':'abc','status':'contacted'}),lambda r:True,True)
   self.assertIn('error',result);write.assert_not_called()
 def test_invalid_routes_and_dates(self):
  for name,args in [('update_enquiry_status',{'enquiry_id':'../keys','status':'contacted'}),('propose_viewing_time',{'viewing_id':'abc','proposed_scheduled_at':'2020-01-01T10:00:00+01:00','note':'test'}),('propose_viewing_time',{'viewing_id':'abc','proposed_scheduled_at':'2099-01-01T10:00:00','note':'test'})]:
   with self.assertRaises(ValueError):prepare_action(name,args)
 def test_read_routes(self):
  for name in ('read_viewings','read_applications','read_maintenance'):
   with patch('staff_agent.read_records',return_value={'records':[]}) as read:
    result,_=execute_staff_tool(self.call(name,{'status':None}));self.assertEqual(result,{'records':[]});read.assert_called_once()

if __name__=='__main__':unittest.main()
