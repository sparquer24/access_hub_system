"""
Marshmallow schemas for Holiday model.
"""
from marshmallow import Schema, fields, validate


class HolidaySchema(Schema):
    id = fields.String(dump_only=True)
    organization_id = fields.String(required=True)
    name = fields.String(required=True, validate=validate.Length(min=1, max=128))
    date = fields.Date(required=True)
    holiday_type = fields.String(
        load_default='public',
        validate=validate.OneOf(['public', 'restricted', 'optional'])
    )
    description = fields.String(allow_none=True, load_default=None)
    is_recurring = fields.Boolean(load_default=False)
    created_at = fields.DateTime(dump_only=True)
    updated_at = fields.DateTime(dump_only=True)


class HolidayCreateSchema(Schema):
    organization_id = fields.String(required=True)
    name = fields.String(required=True, validate=validate.Length(min=1, max=128))
    date = fields.Date(required=True)
    holiday_type = fields.String(
        load_default='public',
        validate=validate.OneOf(['public', 'restricted', 'optional'])
    )
    description = fields.String(allow_none=True, load_default=None)
    is_recurring = fields.Boolean(load_default=False)


class HolidayUpdateSchema(Schema):
    name = fields.String(validate=validate.Length(min=1, max=128))
    date = fields.Date()
    holiday_type = fields.String(
        validate=validate.OneOf(['public', 'restricted', 'optional'])
    )
    description = fields.String(allow_none=True)
    is_recurring = fields.Boolean()


class HolidayListSchema(Schema):
    organization_id = fields.String()
    year = fields.Integer()
    holiday_type = fields.String()
    page = fields.Integer(load_default=1)
    per_page = fields.Integer(load_default=50)
