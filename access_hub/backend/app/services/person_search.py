"""Match registered identities within one tenant without joining every sighting."""
from sqlalchemy import or_, select

from ..models import Employee, OrganizationVisitor


def person_match(model, org_id, text, recorded_name=None):
    term = '%' + text.strip().replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'

    def matches(column):
        return column.ilike(term, escape='!')

    employees = select(Employee.id).where(
        Employee.organization_id == org_id,
        or_(matches(Employee.full_name), matches(Employee.employee_code), matches(Employee.phone_number)))
    visitors = select(OrganizationVisitor.id).where(
        OrganizationVisitor.organization_id == org_id,
        or_(matches(OrganizationVisitor.name), matches(OrganizationVisitor.phone)))
    conditions = [model.employee_id.in_(employees), model.visitor_id.in_(visitors)]
    if recorded_name is not None:
        conditions.append(matches(recorded_name))
    return or_(*conditions)
