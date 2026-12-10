/**
 * The Events section of an organization's page. URL segments after /events:
 *   (none)               list
 *   new                  create
 *   :eventId             overview
 *   :eventId/registrations
 *   :eventId/edit
 *   :eventId/check-in
 */
import React, { useEffect, useRef } from 'react';
import EventList from './EventList';
import EventEditor from './EventEditor';
import EventDetail from './EventDetail';
import EventCheckIn from './EventCheckIn';

const OrganizationEvents = ({ organization, orgId, segments = [], go }) => {
  const rootRef = useRef(null);
  const [first, second] = segments;
  const key = segments.join('/');

  // Moving between list, event and editor starts at the top
  useEffect(() => {
    rootRef.current?.scrollIntoView({ block: 'start' });
  }, [key]);

  let content;
  if (!first) {
    content = <EventList orgId={orgId} organizationName={organization?.name} onOpen={(id) => go(id)} onNew={() => go('new')} onCheckIn={(id) => go(`${id}/check-in`)} />;
  } else if (first === 'new') {
    content = <EventEditor orgId={orgId} organization={organization} onSaved={(e) => go(e.id, { replace: true })} onCancel={() => go('')} />;
  } else if (second === 'edit') {
    content = <EventEditor orgId={orgId} organization={organization} eventId={first} onSaved={() => go(first)} onCancel={() => go(first)} />;
  } else if (second === 'check-in') {
    content = <EventCheckIn orgId={orgId} eventId={first} onBack={() => go(first)} />;
  } else {
    content = (
      <EventDetail
        orgId={orgId}
        organization={organization}
        eventId={first}
        view={second === 'registrations' ? 'registrations' : 'overview'}
        onView={(view) => go(view === 'overview' ? first : `${first}/${view}`, { replace: true })}
        onBack={() => go('')}
        onEdit={() => go(`${first}/edit`)}
        onCheckIn={() => go(`${first}/check-in`)}
      />
    );
  }
  return <div ref={rootRef} className="scroll-mt-4">{content}</div>;
};

export default OrganizationEvents;
