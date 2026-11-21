import unittest,json
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace as Call
from role_policy import allowed_tools
from role_simulation import demo_context,SimulatedBackend
from role_agent import RoleSession

class RoleTests(unittest.TestCase):
 def test_guest_cannot_read_private(self):
  b=SimulatedBackend()
  with self.assertRaises(PermissionError):b.execute(demo_context('guest'),'read_enquiries',{})
 def test_tenant_ownership(self):
  rows=SimulatedBackend().execute(demo_context('tenant'),'read_enquiries',{})['records']
  self.assertEqual([r['id'] for r in rows],['demo-enquiries-a'])
 def test_landlord_ownership(self):
  rows=SimulatedBackend().execute(demo_context('landlord'),'read_viewings',{})['records']
  self.assertEqual([r['id'] for r in rows],['demo-viewings-a'])
 def test_admin_agency(self):
  rows=SimulatedBackend().execute(demo_context('admin'),'read_applications',{})['records']
  self.assertEqual(len(rows),2)
 def test_restricted_admin(self):
  c=demo_context('admin',permissions=['search_properties'])
  self.assertEqual(allowed_tools(c),{'search_properties'})
 def test_cross_owner_write_denied_before_review(self):
  seen=[]
  with self.assertRaises(PermissionError):
   SimulatedBackend().execute(demo_context('landlord'),'update_enquiry_status',{'enquiry_id':'demo-enquiries-b','status':'contacted'},lambda r:seen.append(r) or True)
  self.assertEqual(seen,[])
 def test_cross_agency_write_denied(self):
  with self.assertRaises(PermissionError):SimulatedBackend().execute(demo_context('admin'),'update_enquiry_status',{'enquiry_id':'demo-enquiries-c','status':'contacted'},lambda r:True)
 def test_tenant_write_denied(self):
  with self.assertRaises(PermissionError):SimulatedBackend().execute(demo_context('tenant'),'update_enquiry_status',{'enquiry_id':'demo-enquiries-a','status':'contacted'},lambda r:True)
 def test_confirmation(self):
  b=SimulatedBackend();c=demo_context('landlord');args={'enquiry_id':'demo-enquiries-a','status':'contacted'}
  self.assertTrue(b.execute(c,'update_enquiry_status',args,lambda r:False)['cancelled'])
  self.assertEqual(b.records['enquiries'][0]['status'],'new')
  self.assertTrue(b.execute(c,'update_enquiry_status',args,lambda r:True)['success'])
  self.assertEqual(b.records['enquiries'][0]['status'],'contacted')
 def test_expired(self):
  c=replace(demo_context('admin'),expires_at=datetime.now(timezone.utc)-timedelta(seconds=1))
  with self.assertRaises(PermissionError):allowed_tools(c)
 def test_live_context_blocked(self):
  s=RoleSession(replace(demo_context('admin'),simulation=False))
  with self.assertRaises(PermissionError):s.check()
 def test_identity_change_blocked(self):
  s=RoleSession(demo_context('tenant'));s.context=demo_context('admin')
  with self.assertRaises(PermissionError):s.check()
 def test_separate_sessions(self):
  a=RoleSession(demo_context('tenant'));b=RoleSession(demo_context('tenant'))
  a.history.append('private');self.assertEqual(b.history,[])
  a.backend.records['enquiries'][0]['status']='contacted'
  self.assertEqual(b.backend.records['enquiries'][0]['status'],'new')
 def test_model_cannot_pick_identity(self):
  s=RoleSession(demo_context('guest'))
  result=s.execute(Call(name='read_enquiries',arguments=json.dumps({'role':'admin'})))
  self.assertIn('error',result)

if __name__=='__main__':unittest.main()
