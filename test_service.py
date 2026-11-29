"""Offline contract and authorization checks; never changes live Haven data."""
import json
import io
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
import service as s
from haven_service_client import HavenClient, UpstreamError, get_base_url, STAGING_BASE_URL


def body(role=None, permissions=None, token='delegation-one'):
    value={'conversation_id':'conversation-1','message':'Show my options','context':None,'delegation_token':None}
    if role:
        value.update(context={'user_id':'user-1','roles':[role],'active_role':role,
                              'agency_id':None,'permissions':permissions or []},delegation_token=token)
    return value


class ServiceTests(unittest.TestCase):
    def setUp(self):
        s.sessions.clear()
        self.env=patch.dict('os.environ',{'AI_ASSISTANT_SHARED_SECRET':'test-secret'})
        self.env.start();self.addCleanup(self.env.stop)
        self.client=TestClient(s.app)
        self.headers={'X-Haven-Integration-Secret':'test-secret'}

    def post(self,value=None):
        return self.client.post('/chat',json=value or body(),headers=self.headers)

    def test_auth_before_model(self):
        with patch.object(s,'generate_reply') as generate:
            self.assertEqual(self.client.post('/chat',json=body()).status_code,401)
            generate.assert_not_called()
        self.assertEqual(self.client.get('/health').status_code,200)

    def test_public_landing_is_html_for_cpanel_probe(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/html', response.headers['content-type'])
        self.assertIn('Haven Assistant is running', response.text)

    def test_unconfigured_secret(self):
        with patch.dict('os.environ',{'AI_ASSISTANT_SHARED_SECRET':''}),patch.object(s,'dotenv_values',return_value={}):
            self.assertEqual(self.post().status_code,503)

    def test_reply_contract(self):
        with patch.object(s,'generate_reply',return_value='Available homes'):
            response=self.post()
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json(),{
            'reply':'Available homes',
            'ui':{'type':'property_cards','items':[]},
        })

    def test_context_requires_token_without_echo(self):
        value=body('tenant');value['context']=None
        response=self.post(value)
        self.assertEqual(response.status_code,422)
        self.assertNotIn('delegation-one',response.text)

    def test_role_must_be_held_and_agency_unsupported(self):
        value=body('tenant');value['context']['active_role']='admin'
        self.assertEqual(self.post(value).status_code,422)
        value=body('tenant');value['context']['agency_id']='invented'
        self.assertEqual(self.post(value).status_code,422)

    def test_size_limit(self):
        value=body();value['message']='x'*41000
        self.assertEqual(self.post(value).status_code,413)

    def test_identity_bound_and_permissions_clear_history(self):
        with patch.object(s,'generate_reply',return_value='ok'):
            self.assertEqual(self.post(body('tenant',['viewings:read:own'])).status_code,200)
            state=s.sessions['conversation-1'];state.history=[{'role':'assistant','content':'private'}]
            self.assertEqual(self.post(body('tenant')).status_code,200)
            self.assertEqual(state.history,[])
            self.assertEqual(self.post(body('admin')).status_code,403)
            self.assertEqual(self.post(body()).status_code,403)

    def test_role_permissions_intersection(self):
        self.assertEqual(s.permitted(None),{'search_properties','select_property','create_viewing_request'})
        ctx=s.Context(**body('tenant',['viewings:read:own','enquiries:write'])['context'])
        self.assertIn('read_viewings',s.permitted(ctx))
        self.assertNotIn('update_enquiry_status',s.permitted(ctx))
        ctx=s.Context(**body('agent',['viewings:propose_reschedule:assigned'])['context'])
        self.assertIn('propose_viewing_time',s.permitted(ctx))
        self.assertNotIn('read_enquiries',s.permitted(ctx))

    def test_rate_limit_sanitized(self):
        with patch.object(s,'generate_reply',side_effect=UpstreamError(429,'12')):
            response=self.post()
        self.assertEqual(response.status_code,429)
        self.assertEqual(response.headers['Retry-After'],'12')

    def test_failure_logs_identify_dependency_without_private_input(self):
        value=body('tenant');value['message']='private-message-marker'
        with self.assertLogs('uvicorn.error',level='WARNING') as logs:
            with patch.object(s,'generate_reply',side_effect=UpstreamError(502,reason='invalid_records_shape')):
                response=self.post(value)
        self.assertEqual(response.status_code,502)
        output=' '.join(logs.output)
        self.assertIn('dependency=haven',output)
        self.assertIn('invalid_records_shape',output)
        self.assertNotIn('private-message-marker',output)
        self.assertNotIn('delegation-one',output)

    def test_busy_conversation(self):
        state=s.session_for(s.ChatRequest(**body()))
        try:self.assertEqual(self.post().status_code,409)
        finally:state.lock.release()

    def test_confirmation_retry_uses_same_key_latest_token(self):
        value=body('landlord',['enquiries:write:own_properties'])
        request=s.ChatRequest(**value)
        state=s.Session(('user-1','landlord',None),frozenset())
        state.pending={'name':'update_enquiry_status','args':{'enquiry_id':'e1','status':'contacted'},'code':'ABC','key':'stable-key'}
        request.message='CONFIRM ABC'
        with patch.object(s.HavenClient,'request',side_effect=UpstreamError(502)):
            with self.assertRaises(UpstreamError):s.generate_reply(request,state)
        self.assertEqual(state.pending['key'],'stable-key')
        value['message']='CONFIRM ABC';value['delegation_token']='fresh-token'
        with patch.object(s,'HavenClient') as transport:
            transport.return_value.request.return_value={'success':True}
            reply=s.generate_reply(s.ChatRequest(**value),state)
            transport.assert_called_with('fresh-token')
            self.assertEqual(transport.return_value.request.call_args.kwargs['action_id'],'stable-key')
            self.assertEqual(s.generate_reply(s.ChatRequest(**value),state),reply)
            self.assertEqual(transport.return_value.request.call_count,1)

    def test_confirmation_cannot_grant_access(self):
        request=s.ChatRequest(**body());request.message='CONFIRM ABC'
        state=s.Session(('guest',),frozenset())
        state.pending={'name':'update_enquiry_status','args':{},'code':'ABC','key':'k'}
        with self.assertRaises(s.HTTPException) as caught:s.generate_reply(request,state)
        self.assertEqual(caught.exception.status_code,403)

    def test_schemas_and_price_validation(self):
        for tool in s.TOOLS:
            schema=tool['parameters']
            self.assertEqual(set(schema['required']),set(schema['properties']))
            self.assertFalse(schema['additionalProperties'])
        with self.assertRaises(ValueError):s.validate_args('search_properties',{'max_price':40000000})
        values={'listing_intent':'sale','max_price':40000000}
        s.validate_args('search_properties',values)
        self.assertEqual(values['price_period'],'one_time')

    def test_model_search_then_single_reply(self):
        call=MagicMock(type='function_call',arguments='{}',call_id='call-1')
        call.name='search_properties'
        call.model_dump.return_value={'type':'function_call','name':'search_properties','arguments':'{}','call_id':'call-1'}
        first=SimpleNamespace(status='completed',output=[call],output_text='')
        second=SimpleNamespace(status='completed',output=[],output_text='Here are your options.')
        state=s.Session(('guest',),frozenset())
        with patch.object(s,'get_api_key',return_value='test'),patch.object(s,'OpenAI') as ai,patch.object(s.HavenClient,'read',return_value={'records':[]}) as read:
            ai.return_value.__enter__.return_value.responses.create.side_effect=[first,second]
            self.assertEqual(s.generate_reply(s.ChatRequest(**body()),state),'Here are your options.')
            read.assert_called_once_with('properties',{})
            self.assertEqual(ai.return_value.__enter__.return_value.responses.create.call_count,2)

    def test_model_write_only_prepares_review(self):
        args={'enquiry_id':'e1','status':'qualified'}
        call=MagicMock(type='function_call',arguments=json.dumps(args),call_id='call-1')
        call.name='update_enquiry_status';call.model_dump.return_value={}
        response=SimpleNamespace(status='completed',output=[call],output_text='')
        state=s.Session(('user-1','landlord',None),frozenset());state.seen.add(('enquiries','e1'))
        with patch.object(s,'get_api_key',return_value='test'),patch.object(s,'OpenAI') as ai,patch.object(s.HavenClient,'request') as request:
            ai.return_value.__enter__.return_value.responses.create.return_value=response
            reply=s.generate_reply(s.ChatRequest(**body('landlord',['enquiries:write:own_properties'])),state)
            self.assertIn('CONFIRM ',reply)
            self.assertEqual(state.pending['args'],args)
            request.assert_not_called()

    def test_single_search_result_becomes_current_property_for_follow_up(self):
        filters = {
            'listing_intent':'rent', 'price_period':'annual', 'min_price':None,
            'max_price':None, 'bedrooms':None, 'min_bedrooms':None, 'area':None,
            'location':None, 'city':None, 'state':None, 'page':1, 'limit':25,
        }
        search = MagicMock(type='function_call', arguments=json.dumps(filters), call_id='search-1')
        search.name = 'search_properties'
        search.model_dump.return_value = {'type':'function_call', 'name':'search_properties', 'arguments':json.dumps(filters), 'call_id':'search-1'}
        selected_listing = {'id':'cedar-1','title':'Cedar Court','area':'Idu','bedrooms':2,
                            'available':True,'listing_intent':'rent','price_period':'annual','price':1200000}
        first = SimpleNamespace(status='completed', output=[search], output_text='')
        answer = SimpleNamespace(status='completed', output=[], output_text='Cedar Court is available.')
        state = s.Session(('guest',),frozenset())
        with patch.object(s,'get_api_key',return_value='test'),patch.object(s,'OpenAI') as ai,patch.object(s.HavenClient,'read',return_value={'records':[selected_listing]}):
            client = ai.return_value.__enter__.return_value
            client.responses.create.side_effect = [first,answer]
            s.generate_reply(s.ChatRequest(**body()),state)
        self.assertEqual(state.selected_property_id,'cedar-1')
        follow_up = SimpleNamespace(status='completed', output=[], output_text='What time would you prefer for Cedar Court?')
        with patch.object(s,'get_api_key',return_value='test'),patch.object(s,'OpenAI') as ai:
            client = ai.return_value.__enter__.return_value
            client.responses.create.return_value = follow_up
            value = body();value['message']='I want to schedule a viewing.'
            s.generate_reply(s.ChatRequest(**value),state)
            instructions = client.responses.create.call_args.kwargs['instructions']
        self.assertIn('Cedar Court',instructions)
        self.assertIn('Current visitor-selected property',instructions)

    def test_model_can_select_one_of_multiple_previous_properties(self):
        state = s.Session(('guest',),frozenset())
        state.recent_properties = {
            'cedar-1': {'id':'cedar-1','title':'Cedar Court'},
            'palm-2': {'id':'palm-2','title':'Palm Court'},
        }
        choose = MagicMock(type='function_call', arguments='{"property_id":"cedar-1"}', call_id='choose-1')
        choose.name = 'select_property'
        choose.model_dump.return_value = {'type':'function_call','name':'select_property','arguments':'{"property_id":"cedar-1"}','call_id':'choose-1'}
        first = SimpleNamespace(status='completed', output=[choose], output_text='')
        answer = SimpleNamespace(status='completed', output=[], output_text='Cedar Court is selected.')
        with patch.object(s,'get_api_key',return_value='test'),patch.object(s,'OpenAI') as ai:
            ai.return_value.__enter__.return_value.responses.create.side_effect=[first,answer]
            s.generate_reply(s.ChatRequest(**body()),state)
        self.assertEqual(state.selected_property_id,'cedar-1')

    def test_property_cards_use_haven_data_not_model_text(self):
        rows=[{
            'id':'cedar-1','title':'Cedar Court','property_type':'Apartment',
            'area':'Idu','address':'Idu, Abuja','bedrooms':2,'bathrooms':2,
            'listing_intent':'rent','price':1200000,'currency':'NGN',
            'price_period':'annual','images':['/images/cedar.jpg'],
            'property_page_url':'https://haven.example/properties/cedar-1','available':True,
        }]
        card=s.property_cards(rows,'cedar-1')[0]
        self.assertEqual(card['id'],'cedar-1')
        self.assertEqual(card['valuation'],1200000)
        self.assertEqual(card['price_period'],'annual')
        self.assertEqual(card['image'],'/images/cedar.jpg')
        self.assertIsNone(s.property_cards([{**rows[0],'property_page_url':'javascript:alert(1)'}])[0]['property_page_url'])

    def test_guest_viewing_request_uses_selected_property_and_idempotency(self):
        state=s.Session(('guest',),frozenset())
        state.selected_property_id='cedar-1'
        state.recent_properties={'cedar-1':{'id':'cedar-1','title':'Cedar Court','listing_intent':'rent','available':True}}
        when=(datetime.now(timezone.utc)+timedelta(days=2)).astimezone().isoformat()
        args={'scheduled_at':when,'full_name':'Ada Okafor','email':'ada@example.test','phone':'+2348000000000','note':None}
        call=MagicMock(type='function_call',arguments=json.dumps(args),call_id='viewing-1')
        call.name='create_viewing_request';call.model_dump.return_value={}
        response=SimpleNamespace(status='completed',output=[call],output_text='')
        with patch.object(s,'get_api_key',return_value='test'),patch.object(s,'OpenAI') as ai,patch.object(s.HavenClient,'request',return_value={'success':True,'data':{'status':'requested','viewing_id':'v1'}}) as request:
            ai.return_value.__enter__.return_value.responses.create.return_value=response
            reply=s.generate_reply(s.ChatRequest(**body()),state)
        self.assertIn('Cedar Court',reply)
        self.assertEqual(request.call_args.args[0],'/viewing-requests')
        self.assertTrue(request.call_args.kwargs['public'])
        self.assertEqual(request.call_args.kwargs['action_id'],s.direct_action_key(state,'create_viewing_request',{'property_id':'cedar-1',**args}))

    def test_automatic_enquiry_event_reads_then_delivers_email(self):
        event=s.EnquiryCreatedEvent(event='enquiry.created',event_id='event-1',occurred_at='2026-11-29T10:00:00Z',
            enquiry_id='enquiry-1',context=body('landlord',['enquiries:read:own_properties','enquiries:reply:own_properties'])['context'],delegation_token='delegation')
        completed=SimpleNamespace(status='completed',output_text='Thank you for your enquiry. We will respond shortly.')
        with patch.object(s,'get_api_key',return_value='test'),patch.object(s.HavenClient,'read',return_value={'records':[{'_id':'enquiry-1','message':'Is Saturday available?'}]}),patch.object(s.HavenClient,'request',return_value={'success':True,'data':{'delivery_status':'delivered'}}) as request,patch.object(s,'OpenAI') as ai:
            ai.return_value.__enter__.return_value.responses.create.return_value=completed
            outcome=s.generate_automatic_enquiry_reply(event)
        self.assertEqual(outcome,{'status':'processed','delivery_status':'delivered'})
        self.assertEqual(request.call_args.args[0],'/enquiries/enquiry-1/replies')
        self.assertEqual(request.call_args.args[2]['channel'],'email')
        self.assertEqual(request.call_args.kwargs['action_id'],'enquiry-event-1')

    def test_enquiry_event_requires_shared_secret_and_returns_delivery_state(self):
        payload={
            'event':'enquiry.created','event_id':'event-2','occurred_at':'2026-11-29T10:00:00Z',
            'enquiry_id':'enquiry-2','context':body('landlord',['enquiries:read:own_properties','enquiries:reply:own_properties'])['context'],
            'delegation_token':'delegation',
        }
        self.assertEqual(self.client.post('/events/enquiry-created',json=payload).status_code,401)
        with patch.object(s,'generate_automatic_enquiry_reply',return_value={'status':'processed','delivery_status':'delivered'}):
            response=self.client.post('/events/enquiry-created',json=payload,headers=self.headers)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json(),{'status':'processed','delivery_status':'delivered'})


class TransportTests(unittest.TestCase):
    def test_staging_default_and_config_validation(self):
        with patch.dict('os.environ',{'HAVEN_AGENT_BASE_URL':''}),patch('haven_service_client.dotenv_values',return_value={}):
            self.assertEqual(get_base_url(),STAGING_BASE_URL)
        for invalid in ('http://example.com/api/v1/agent','https://example.com/api/v1/agent?token=x','https://user:secret@example.com/api/v1/agent'):
            with patch.dict('os.environ',{'HAVEN_AGENT_BASE_URL':invalid}):
                with self.assertRaises(UpstreamError):get_base_url()

    def test_confirmed_role_suffixes(self):
        for role,suffix in [('tenant','own'),('landlord','own_properties'),('agent','assigned'),('admin','platform')]:
            ctx=s.Context(**body(role,['maintenance:read:'+suffix])['context'])
            self.assertIn('read_maintenance',s.permitted(ctx))
        ctx=s.Context(**body('admin',['maintenance:read:all'])['context'])
        self.assertNotIn('read_maintenance',s.permitted(ctx))

    def test_headers_and_private_guest_denial(self):
        with patch('haven_service_client.get_haven_api_key',return_value='test-agent-key'),patch('haven_service_client.build_opener') as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value=b'{"success":true}'
            HavenClient('delegated').request('/drafts','POST',{},action_id='action-1')
            request=opener.return_value.open.call_args.args[0]
            headers={k.lower():v for k,v in request.header_items()}
            self.assertEqual(headers['x-haven-delegation'],'delegated')
            self.assertEqual(headers['x-agent-api-key'],'test-agent-key')
            self.assertEqual(headers['idempotency-key'],'action-1')
            with self.assertRaises(UpstreamError):HavenClient().request('/enquiries')
            self.assertEqual(opener.return_value.open.call_count,1)

    def test_pagination_private_sanitization(self):
        payload={'success':True,'data':[{'_id':'e1','email':'private@example.test','status':'new','property_id':{'_id':'p1','name':'Home','secret':'no'}}],
                 'meta':{'page':2,'limit':5,'total':8,'pages':2,'secret':'no'}}
        with patch.object(HavenClient,'request',return_value=payload) as request:
            result=HavenClient('d').read('enquiries',{'page':2,'limit':5})
            self.assertIn('page=2',request.call_args.args[0])
            self.assertNotIn('email',result['records'][0])
            self.assertNotIn('secret',json.dumps(result))
            self.assertEqual(result['meta']['total'],8)
        with self.assertRaises(ValueError):HavenClient('d').read('enquiries',{'limit':51})


class CpanelEntryPointTests(unittest.TestCase):
    def test_passenger_wsgi_adapter_serves_health(self):
        from passenger_wsgi import application
        captured = {}

        def start_response(status, headers, exc_info=None):
            captured['status'] = status
            captured['headers'] = dict(headers)

        environ = {
            'REQUEST_METHOD': 'GET', 'SCRIPT_NAME': '', 'PATH_INFO': '/health',
            'QUERY_STRING': '', 'SERVER_NAME': 'example.test', 'SERVER_PORT': '443',
            'SERVER_PROTOCOL': 'HTTP/1.1', 'wsgi.version': (1, 0),
            'wsgi.url_scheme': 'https', 'wsgi.input': io.BytesIO(),
            'wsgi.errors': io.StringIO(), 'wsgi.multithread': False,
            'wsgi.multiprocess': False, 'wsgi.run_once': False,
        }
        response = application(environ, start_response)
        try:
            payload = b''.join(response)
        finally:
            if hasattr(response, 'close'):
                response.close()
        self.assertEqual(captured['status'], '200 OK')
        self.assertEqual(payload, b'{"status":"ok"}')

    def test_passenger_entry_point_exports_wsgi_callable(self):
        from passenger_wsgi import application
        self.assertTrue(callable(application))

    def test_passenger_probe_returns_html(self):
        from passenger_probe import application
        captured = {}

        def start_response(status, headers, exc_info=None):
            captured['status'] = status
            captured['headers'] = dict(headers)

        response = application({}, start_response)
        self.assertEqual(captured['status'], '200 OK')
        self.assertIn('text/html', captured['headers']['Content-Type'])
        self.assertIn(b'cPanel Passenger probe is running', b''.join(response))

if __name__=='__main__':unittest.main()
