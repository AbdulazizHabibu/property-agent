"""Isolated fictional data for role development. Never calls Haven or writes live records."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from role_policy import UserContext, ROLE_TOOLS, allowed_tools, can_access_record
from staff_api import prepare_action


def demo_context(role, user_id=None, agency_id='demo-agency-a', permissions=None):
    if role not in ROLE_TOOLS:
        raise ValueError('Unknown demonstration role.')
    return UserContext(user_id or {'guest':'demo-guest','tenant':'demo-tenant-a','landlord':'demo-owner-a','admin':'demo-admin-a'}[role],
                       role, agency_id, ROLE_TOOLS[role] if permissions is None else frozenset(permissions),
                       datetime.now(timezone.utc) + timedelta(hours=1))


class SimulatedBackend:
    def __init__(self):
        self.records = {name: [] for name in ('enquiries','viewings','applications','maintenance')}
        for resource in self.records:
            for suffix, agency, tenant, owner in [('a','a','a','a'),('b','a','b','b'),('c','b','c','c')]:
                self.records[resource].append({'id':f'demo-{resource}-{suffix}',
                    'agency_id':f'demo-agency-{agency}', 'tenant_id':f'demo-tenant-{tenant}',
                    'landlord_id':f'demo-owner-{owner}', 'property_id':f'demo-property-{suffix}',
                    'status':{'enquiries':'new','viewings':'requested','applications':'submitted','maintenance':'open'}[resource],
                    'message':f'Fictional {resource} record {suffix.upper()} for role testing.'})
        self.properties = [dict(id='demo-property-'+suffix, agency_id='demo-agency-'+agency,
            title='Fictional '+area+' apartment', area=area, city='Abuja', state='FCT',
            bedrooms=beds, price=price, listing_intent='rent', price_period='annual',currency='NGN',available=True)
            for suffix,agency,area,beds,price in [('a','a','Idu',2,2000000),('b','a','Lokogoma',3,3500000),('c','b','Idu',2,1500000)]]
        self.drafts = []

    def execute(self, context, name, args, approve=None):
        if not context.simulation:
            raise PermissionError('Simulation contexts cannot be used for live access.')
        if name not in allowed_tools(context):
            raise PermissionError('Your role or permissions do not allow this tool.')
        if not isinstance(args, dict):
            raise ValueError('Arguments must be an object.')
        if name == 'search_properties':
            from chat_once import SEARCH_FIELDS
            if set(args) - set(SEARCH_FIELDS):
                raise ValueError('Unknown property filter.')
            rows=[]
            for row in self.properties:
                if row['agency_id'] != context.agency_id:
                    continue
                if any(args.get(k) is not None and str(row.get(k,'')).casefold()!=str(args[k]).casefold() for k in ('area','city','state','listing_intent','price_period','bedrooms')):
                    continue
                if args.get('location') and args['location'].casefold() not in (row['area']+' '+row['city']+' '+row['state']).casefold():
                    continue
                if args.get('min_bedrooms') is not None and row['bedrooms']<args['min_bedrooms']:
                    continue
                if args.get('max_price') is not None and row['price']>args['max_price']:
                    continue
                if args.get('min_price') is not None and row['price']<args['min_price']:
                    continue
                rows.append({k:v for k,v in row.items() if k!='agency_id'})
            return {'simulation':True,'properties':deepcopy(rows)}
        if name.startswith('read_'):
            resource=name.removeprefix('read_')
            if resource not in self.records or set(args)-({'status','search'} if resource=='enquiries' else {'status'}):
                raise ValueError('Unsupported read filters.')
            rows=[]
            for row in self.records[resource]:
                if not can_access_record(context,row):
                    continue
                if args.get('status') and row['status'] != args['status']:
                    continue
                if args.get('search') and args['search'].casefold() not in row['message'].casefold():
                    continue
                rows.append({k:v for k,v in row.items() if k not in ('agency_id','tenant_id','landlord_id')})
            return {'simulation':True,'records':deepcopy(rows)}
        # Check ownership BEFORE showing a confirmation or returning record details.
        resource='viewings' if name=='propose_viewing_time' else 'enquiries'
        identifier=args.get('viewing_id' if resource=='viewings' else 'enquiry_id')
        row=next((r for r in self.records[resource] if r['id']==identifier and can_access_record(context,r)),None)
        if row is None:
            raise PermissionError('Record not found or not accessible.')
        method,path,body=prepare_action(name,args)
        if approve is None or not approve({'simulation':True,'action':name,'method':method,'route':path,'body':body}):
            return {'simulation':True,'cancelled':True}
        # Recheck session and record access after the review dialog.
        if name not in allowed_tools(context) or not can_access_record(context,row):
            raise PermissionError('Permission changed or session expired.')
        if name=='update_enquiry_status':row['status']=body['status']
        elif name=='propose_viewing_time':row['proposed_scheduled_at']=body['proposed_scheduled_at']
        else:self.drafts.append(deepcopy(body))
        return {'simulation':True,'success':True,'message':'Changed fictional data in this simulation only. Nothing sent to Haven.'}
