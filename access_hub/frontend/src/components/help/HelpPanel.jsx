/**
 * The help panel: slides in from the right on every screen size.
 *   This page: where you are (page › tab › sub-tab), what you have selected or
 *              open, what you can do, how-to steps, the page's other sections
 *   Browse:    every page your role can open, by area
 *   Search:    across the whole guide
 * Blocks can carry flowcharts, an add/view/change/remove table and form
 * guides (HelpBlocks.jsx). "Show me" closes help and points at the real
 * button; "Back to ..." closes help and returns to what you had open.
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import {
  ArrowLeft, ArrowRight, BookOpen, ChevronDown, ChevronRight, Compass, CornerDownLeft, Lightbulb, ListChecks, Mail, MousePointerClick, Search, X,
} from 'lucide-react';
import { CrudTable, FlowChart, FormGuide, spotlight } from './HelpBlocks';
import {
  AREAS, FOCUS, ROLE_LABELS, ROLE_START, TOPICS, canSeeTopic, forRole, itemText, titleOf,
} from './helpContent';

const HIDDEN_FROM_BROWSE = new Set(['general', 'auth.unauthorized', 'orgadmin.pages']);

/** What the panel shows for a topic and section, following a section's ref. */
export const resolveTopic = (topicId, sectionId, subsectionId) => {
  const topic = TOPICS[topicId] || TOPICS.general;
  const section = (sectionId && topic.sections?.[sectionId]) || null;
  let refTopic = null;
  let refSection = null;
  if (section?.ref) {
    refTopic = TOPICS[section.ref] || null;
    const refId = section.refSection || subsectionId;
    refSection = (refId && refTopic?.sections?.[refId]) || null;
  }
  return { topic, section, refTopic, refSection };
};

const flowWords = (steps) => (steps || []).flatMap((s) => (typeof s === 'string'
  ? [s]
  : [s.text, s.who, ...(s.branches || []).flatMap((b) => [b.label, ...flowWords(b.steps)])]));

const words = (entry) => [
  entry.title, entry.summary,
  ...(entry.tasks || []).map(itemText),
  ...(entry.tips || []).map(itemText),
  ...(entry.guides || []).flatMap((g) => [g.title, ...g.steps]),
  ...Object.values(entry.crud || {}).flat().map(itemText),
  ...(entry.forms || []).flatMap((f) => [f.title, f.opener, ...(f.fields || []).flatMap((x) => [x.label, x.help])]),
  ...(entry.flows || []).flatMap((f) => [f.title, ...flowWords(f.steps)]),
].filter(Boolean).join(' ').toLowerCase();

const Bullets = ({ items }) => {
  if (!items.length) return null;
  return (
    <ul className="space-y-1.5 text-sm text-fg">
      {items.map((item) => (
        <li key={itemText(item)} className="flex gap-2">
          <span className="mt-[0.45rem] h-1.5 w-1.5 shrink-0 rounded-full bg-brand-500" aria-hidden="true" />
          <span>{itemText(item)}</span>
        </li>
      ))}
    </ul>
  );
};

const Tips = ({ items }) => {
  if (!items.length) return null;
  return (
    <div className="rounded-xl bg-surface-muted px-3 py-2.5">
      <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-fg-muted">
        <Lightbulb className="h-3.5 w-3.5 text-amber-500" aria-hidden="true" /> Good to know
      </p>
      <ul className="space-y-1 text-xs text-fg-muted">
        {items.map((tip) => <li key={itemText(tip)}>{itemText(tip)}</li>)}
      </ul>
    </div>
  );
};

const Guides = ({ guides, defaultOpen = false }) => {
  if (!guides.length) return null;
  return (
    <div className="space-y-2">
      {guides.map((guide, i) => (
        <details key={guide.title} open={defaultOpen && i === 0} className="group rounded-xl border border-line bg-surface">
          <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 text-sm font-semibold text-fg [&::-webkit-details-marker]:hidden">
            <ListChecks className="h-4 w-4 shrink-0 text-brand-600" aria-hidden="true" />
            <span className="flex-1">How to: {guide.title}</span>
            <ChevronDown className="h-4 w-4 text-fg-subtle transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <ol className="space-y-2 border-t border-line px-3 py-3">
            {guide.steps.map((step, n) => (
              <li key={step} className="flex gap-2.5 text-sm text-fg">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand-600 text-[0.7143rem] font-bold text-white">{n + 1}</span>
                <span>{step}</span>
              </li>
            ))}
          </ol>
        </details>
      ))}
    </div>
  );
};

/** One block of guide: title, summary, tasks, how-tos, flowcharts, CRUD, forms, tips. */
const GuideBlock = ({ entry, role, eyebrow, highlight = false, openFirstGuide = false, action, onShow, skip }) => {
  const tasks = forRole(entry.tasks, role);
  const guides = forRole(entry.guides, role);
  const tips = forRole(entry.tips, role);
  // A flow or form already shown higher up the panel isn't repeated
  const forms = forRole(entry.forms, role).filter((f) => !skip?.forms.has(f));
  const flows = (entry.flows || []).filter((f) => !skip?.flows.has(f));
  forms.forEach((f) => skip?.forms.add(f));
  flows.forEach((f) => skip?.flows.add(f));
  return (
    <section className={`space-y-3 rounded-2xl border p-4 ${highlight ? 'border-brand-200 bg-brand-50/60 dark:bg-brand-500/10' : 'border-line bg-surface'}`}>
      <div>
        {eyebrow && <p className="ah-eyebrow">{eyebrow}</p>}
        <h3 className="mt-0.5 font-semibold text-fg">{entry.title}</h3>
        {entry.summary && <p className="mt-0.5 text-sm text-fg-muted">{entry.summary}</p>}
      </div>
      {tasks.length > 0 && (
        <div>
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-fg-subtle">What you can do</p>
          <Bullets items={tasks} />
        </div>
      )}
      {entry.crud && <CrudTable crud={entry.crud} role={role} onShow={onShow} />}
      <Guides guides={guides} defaultOpen={openFirstGuide} />
      {forms.map((form, i) => (
        <FormGuide key={form.title} form={form} role={role} onShow={onShow} open={openFirstGuide && !guides.length && i === 0} />
      ))}
      {flows.map((flow) => <FlowChart key={flow.title} flow={flow} />)}
      <Tips items={tips} />
      {action}
    </section>
  );
};

const HelpPanel = ({ open, onClose, here, target, page, focus, orgNav, role, user, modules, pathname }) => {
  const navigate = useNavigate();
  const [view, setView] = useState({ mode: 'here' }); // here | browse | topic
  const [query, setQuery] = useState('');
  const panelRef = useRef(null);
  const returnFocus = useRef(null);

  // Each opening starts on this page (or on the topic asked for)
  useEffect(() => {
    if (!open) return;
    setQuery('');
    setView(target ? { mode: 'topic', topic: target.topic, section: target.section } : { mode: 'here' });
  }, [open, target, pathname]);

  useEffect(() => {
    if (!open) return undefined;
    returnFocus.current = document.activeElement;
    panelRef.current?.focus();
    const onKey = (e) => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } };
    window.addEventListener('keydown', onKey, true);
    return () => {
      window.removeEventListener('keydown', onKey, true);
      returnFocus.current?.focus?.();
    };
  }, [open, onClose]);

  const visibleTopics = useMemo(
    () => Object.entries(TOPICS).filter(([id, t]) => !HIDDEN_FROM_BROWSE.has(id) && canSeeTopic(t, role, modules)),
    [role, modules],
  );

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (q.length < 2) return [];
    const parts = q.split(/\s+/);
    const hits = [];
    visibleTopics.forEach(([id, topic]) => {
      if (parts.every((p) => words(topic).includes(p) || topic.title.toLowerCase().includes(p))) {
        hits.push({ topic: id, title: topic.title, where: AREAS.find((a) => a.id === topic.area)?.label, summary: topic.summary });
      }
      Object.entries(topic.sections || {}).forEach(([sid, section]) => {
        const target = section.ref ? { ...TOPICS[section.ref], title: section.title } : section;
        if (target && parts.every((p) => words(target).includes(p))) {
          hits.push({ topic: id, section: sid, title: section.title, where: topic.title, summary: target.summary });
        }
      });
    });
    return hits.slice(0, 40);
  }, [query, visibleTopics]);

  if (!open) return null;

  /* ── Moving around ─────────────────────────────────────────────── */
  // Org admins can always reach their own organization's sections
  const orgPath = (tab, section) => {
    if (role !== 'org_admin' || !user?.organization_id) return null;
    const sub = section && tab !== 'events' ? `/${section}` : '';
    return `/admin-panel/organizations/${user.organization_id}/${tab}${sub}`;
  };

  /** A function that opens the page (and section) of a topic, or null when it can't. */
  const goTo = (topicId, sectionId) => {
    const topic = TOPICS[topicId];
    if (!canSeeTopic(topic, role, modules)) return null;
    const section = sectionId ? topic.sections?.[sectionId] : null;

    // A tab of the page you are on
    if (section && here.topic === topicId && page?.goSection) {
      return () => { page.goSection(sectionId); onClose(); };
    }
    if (section?.anchor) {
      return () => {
        onClose();
        if (pathname === '/') document.getElementById(section.anchor)?.scrollIntoView({ behavior: 'smooth' });
        else navigate('/');
      };
    }
    if (section?.to) return () => { navigate(section.to); onClose(); };
    if (topic.orgTab) {
      // Event parts other than the list belong to one event: nowhere to jump to
      if (topic.orgTab === 'events' && sectionId && sectionId !== 'list') return null;
      if (orgNav?.sections.some((s) => s.id === topic.orgTab)) {
        return () => { orgNav.go(topic.orgTab, sectionId); onClose(); };
      }
      const path = orgPath(topic.orgTab, sectionId);
      return path ? () => { navigate(path); onClose(); } : null;
    }
    if (topic.to && (topic.to !== pathname || section)) return () => { navigate(topic.to); onClose(); };
    return null;
  };

  const isHere = (topicId, sectionId) => here.topic === topicId && (!sectionId || here.section === sectionId);

  // Close help and point at the real button on the page (only for this page)
  const showMe = (id) => { onClose(); spotlight(id); };

  /* ── Views ─────────────────────────────────────────────────────── */
  const shown = view.mode === 'topic'
    ? { topic: view.topic, section: view.section, subsection: undefined }
    : here;
  const { topic, section, refTopic, refSection } = resolveTopic(shown.topic, shown.section, shown.subsection);
  const topicId = TOPICS[shown.topic] ? shown.topic : 'general';
  const area = AREAS.find((a) => a.id === topic.area);
  const crumbs = [area?.label, topic.title, section?.title, refSection?.title].filter(Boolean);
  const focusEntry = view.mode === 'here' && focus ? FOCUS[focus.key] : null;
  const browsing = view.mode === 'topic' && !isHere(view.topic, view.section);
  const goThere = browsing ? goTo(view.topic, view.section) : null;
  // "Show me" points at things on the screen you are on, not on a page you are reading about
  const onShow = browsing ? null : showMe;
  const skip = { forms: new Set(), flows: new Set() };
  const focusTitle = focusEntry ? titleOf(focusEntry, focus.data) : null;

  // The deepest thing we know about comes first, then the page around it
  const blocks = [];
  if (refSection) blocks.push({ key: 'refSection', entry: refSection, eyebrow: 'This part' });
  if (refTopic) blocks.push({ key: 'refTopic', entry: { ...refTopic, title: section.title }, eyebrow: refSection ? `In ${section.title}` : 'This section' });
  if (section && !section.ref) blocks.push({ key: 'section', entry: section, eyebrow: 'This section' });
  blocks.push({ key: 'topic', entry: topic, eyebrow: blocks.length ? `About ${topic.title}` : (browsing ? 'Page' : 'You are on') });

  const listTopic = refTopic || topic;
  const listTopicId = refTopic ? section.ref : topicId;
  const currentListSection = refTopic ? (section.refSection || shown.subsection) : shown.section;
  const sectionList = Object.entries(listTopic.sections || {});
  const orgSections = topic.area === 'organization' && orgNav ? orgNav.sections : null;

  const starts = (ROLE_START[role] || []).filter((s) => canSeeTopic(TOPICS[s.topic], role, modules));

  const openTopic = (id, sid) => {
    setQuery('');
    if (isHere(id, sid)) setView({ mode: 'here' });
    else setView({ mode: 'topic', topic: id, section: sid });
    panelRef.current?.querySelector('[data-help-scroll]')?.scrollTo({ top: 0 });
  };

  const renderHere = () => (
    <>
      <nav aria-label="You are here" className="flex flex-wrap items-center gap-1 text-xs text-fg-muted">
        <Compass className="h-3.5 w-3.5 text-brand-600" aria-hidden="true" />
        {crumbs.map((c, i) => (
          <React.Fragment key={`${c}-${i}`}>
            {i > 0 && <ChevronRight className="h-3 w-3 text-fg-subtle" aria-hidden="true" />}
            <span className={i === crumbs.length - 1 ? 'font-semibold text-fg' : ''}>{c}</span>
          </React.Fragment>
        ))}
      </nav>

      {browsing && (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="ah-btn ah-btn-secondary ah-btn-sm" onClick={() => setView({ mode: 'here' })}>
            <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to this page
          </button>
          {goThere && (
            <button type="button" className="ah-btn ah-btn-primary ah-btn-sm" onClick={goThere}>
              Go there <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </div>
      )}

      {focusEntry && (
        <GuideBlock
          entry={{ ...focusEntry, title: focusTitle }}
          role={role}
          eyebrow={<><MousePointerClick className="h-3.5 w-3.5" aria-hidden="true" /> Right now</>}
          highlight
          openFirstGuide
          onShow={onShow}
          skip={skip}
          action={(
            <button type="button" className="ah-btn ah-btn-secondary ah-btn-sm" onClick={onClose}>
              <CornerDownLeft className="h-4 w-4" aria-hidden="true" /> Back to {focusTitle}
            </button>
          )}
        />
      )}

      {blocks.map((b, i) => (
        <GuideBlock
          key={b.key}
          entry={b.entry}
          role={role}
          eyebrow={b.eyebrow}
          highlight={!focusEntry && i === 0}
          openFirstGuide={!focusEntry && i === 0}
          onShow={onShow}
          skip={skip}
        />
      ))}

      {sectionList.length > 0 && (
        <section>
          <h3 className="ah-field-label">{refTopic ? `Parts of ${section.title}` : `Sections of ${topic.title}`}</h3>
          <ul className="divide-y divide-line rounded-xl border border-line">
            {sectionList.map(([sid, s]) => {
              const active = sid === currentListSection;
              // A page that shows another topic's parts (the Gate) switches them itself
              const go = refTopic
                ? (page?.goSubsection && here.topic === topicId && !browsing ? () => { page.goSubsection(sid); onClose(); } : null)
                : goTo(listTopicId, sid);
              return (
                <li key={sid}>
                  <button type="button"
                    onClick={() => (active && !browsing ? setView({ mode: 'here' }) : openTopic(listTopicId, sid))}
                    className={`flex w-full items-start gap-3 px-3 py-2.5 text-left hover:bg-surface-muted ${active ? 'bg-brand-50/60 dark:bg-brand-500/10' : ''}`}>
                    <span className="min-w-0 flex-1">
                      <span className={`block text-sm font-semibold ${active ? 'text-brand-700' : 'text-fg'}`}>{s.title}</span>
                      {(s.summary || (s.ref && TOPICS[s.ref]?.summary)) && (
                        <span className="block text-xs text-fg-muted">{s.summary || TOPICS[s.ref].summary}</span>
                      )}
                    </span>
                    {active ? <span className="shrink-0 text-[0.7857rem] font-semibold text-brand-600">Here</span>
                      : <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" />}
                  </button>
                  {!active && go && (
                    <button type="button" onClick={go} className="mb-2 ml-3 text-xs font-semibold text-brand-700 hover:underline">
                      Open {s.title} <ArrowRight className="inline h-3 w-3" aria-hidden="true" />
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {orgSections && (
        <section>
          <h3 className="ah-field-label">All sections of this organization</h3>
          <ul className="divide-y divide-line rounded-xl border border-line">
            {orgSections.map((s) => {
              const active = here.topic === `org.${s.id}`;
              const Icon = s.icon;
              return (
                <li key={s.id}>
                  <button type="button" onClick={() => { orgNav.go(s.id); onClose(); }}
                    className={`flex w-full items-start gap-3 px-3 py-2.5 text-left hover:bg-surface-muted ${active ? 'bg-brand-50/60 dark:bg-brand-500/10' : ''}`}>
                    {Icon && <Icon className={`mt-0.5 h-5 w-5 shrink-0 ${active ? 'text-brand-600' : 'text-fg-subtle'}`} aria-hidden="true" />}
                    <span className="min-w-0 flex-1">
                      <span className={`block text-sm font-semibold ${active ? 'text-brand-700' : 'text-fg'}`}>{s.label}</span>
                      <span className="block text-xs text-fg-muted">{s.hint}</span>
                    </span>
                    {active && <span className="shrink-0 text-[0.7857rem] font-semibold text-brand-600">Here</span>}
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {starts.length > 0 && !browsing && (
        <section>
          <h3 className="ah-field-label">Getting started · {ROLE_LABELS[role]}</h3>
          <ol className="space-y-1.5">
            {starts.map((step, i) => (
              <li key={step.label}>
                <button type="button" onClick={() => openTopic(step.topic, step.section)}
                  className="group flex w-full items-center gap-3 rounded-xl border border-line px-3 py-2.5 text-left text-sm text-fg hover:border-brand-200 hover:bg-brand-50/50">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-600 text-xs font-bold text-white">{i + 1}</span>
                  <span className="flex-1">{step.label}</span>
                  <ArrowRight className="h-4 w-4 text-fg-subtle transition-transform group-hover:translate-x-0.5 group-hover:text-brand-600" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ol>
        </section>
      )}

      <button type="button" onClick={() => setView({ mode: 'browse' })}
        className="flex w-full items-center gap-3 rounded-xl border border-dashed border-line px-3 py-3 text-left text-sm font-semibold text-fg hover:border-brand-200 hover:bg-brand-50/40">
        <BookOpen className="h-5 w-5 text-brand-600" aria-hidden="true" />
        <span className="flex-1">Browse the full guide</span>
        <ChevronRight className="h-4 w-4 text-fg-subtle" aria-hidden="true" />
      </button>
    </>
  );

  const renderBrowse = () => (
    <>
      <button type="button" className="ah-btn ah-btn-secondary ah-btn-sm" onClick={() => setView({ mode: 'here' })}>
        <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to this page
      </button>
      <p className="text-sm text-fg-muted">Every page you can open as <span className="font-semibold text-fg">{ROLE_LABELS[role]}</span>.</p>
      {AREAS.map((a) => {
        const list = visibleTopics.filter(([, t]) => t.area === a.id);
        if (!list.length) return null;
        return (
          <section key={a.id}>
            <h3 className="ah-field-label">{a.label}</h3>
            <ul className="divide-y divide-line rounded-xl border border-line">
              {list.map(([id, t]) => (
                <li key={id}>
                  <button type="button" onClick={() => openTopic(id)}
                    className={`flex w-full items-start gap-3 px-3 py-2.5 text-left hover:bg-surface-muted ${here.topic === id ? 'bg-brand-50/60 dark:bg-brand-500/10' : ''}`}>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold text-fg">{t.title}</span>
                      <span className="block text-xs text-fg-muted">{t.summary}</span>
                    </span>
                    {here.topic === id ? <span className="shrink-0 text-[0.7857rem] font-semibold text-brand-600">Here</span>
                      : <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" />}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </>
  );

  const renderResults = () => (
    <section aria-live="polite">
      <h3 className="ah-field-label">{results.length ? `Results for “${query.trim()}”` : `Nothing found for “${query.trim()}”`}</h3>
      {results.length > 0 ? (
        <ul className="divide-y divide-line rounded-xl border border-line">
          {results.map((r) => (
            <li key={`${r.topic}/${r.section || ''}`}>
              <button type="button" onClick={() => openTopic(r.topic, r.section)}
                className="flex w-full items-start gap-3 px-3 py-2.5 text-left hover:bg-surface-muted">
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold text-fg">{r.title}</span>
                  <span className="block text-[0.7857rem] text-fg-subtle">{r.where}</span>
                  {r.summary && <span className="block text-xs text-fg-muted">{r.summary}</span>}
                </span>
                <ChevronRight className="mt-0.5 h-4 w-4 shrink-0 text-fg-subtle" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">Try another word, or browse the full guide.</p>
      )}
    </section>
  );

  const searching = query.trim().length >= 2;

  return createPortal(
    <div className="fixed inset-0 z-[1080]" role="dialog" aria-modal="true" aria-labelledby="help-panel-title" data-help-panel>
      <div className="absolute inset-0 bg-black/40 animate-fadeIn" onClick={onClose} />
      <aside ref={panelRef} tabIndex={-1}
        className="absolute bottom-0 right-0 top-0 flex w-full flex-col sm:max-w-lg xl:max-w-xl bg-surface text-fg shadow-2xl outline-none animate-slideIn">
        <div className="border-b border-line px-5 pb-3 pt-4">
          <div className="flex items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
                <BookOpen className="h-[1.2857rem] w-[1.2857rem]" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <h2 id="help-panel-title" className="font-display text-lg font-bold leading-tight text-fg">Help &amp; guide</h2>
                <p className="truncate text-xs text-fg-subtle">For {ROLE_LABELS[role]}</p>
              </div>
            </div>
            <button type="button" onClick={onClose} aria-label="Close help"
              className="flex h-9 w-9 items-center justify-center rounded-xl text-fg-muted hover:bg-surface-muted">
              <X className="h-5 w-5" />
            </button>
          </div>
          <label className="relative mt-3 block">
            <span className="sr-only">Search the guide</span>
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-fg-subtle" aria-hidden="true" />
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
              placeholder="Search the guide, e.g. “add camera”"
              className="h-9 w-full rounded-xl border border-line bg-surface pl-9 pr-3 text-sm text-fg placeholder:text-fg-subtle focus:border-brand-300 focus:outline-none focus:ring-2 focus:ring-brand-100" />
          </label>
        </div>

        <div data-help-scroll className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {searching ? renderResults() : view.mode === 'browse' ? renderBrowse() : renderHere()}

          <section className="rounded-2xl border border-line bg-surface-muted p-4">
            <h3 className="flex items-center gap-2 font-semibold text-fg"><Mail className="h-4 w-4 text-brand-600" aria-hidden="true" /> Still stuck?</h3>
            <p className="mt-1 text-sm text-fg-muted">
              {role === 'guest' || role === 'super_admin'
                ? <>Contact AccessHub from the <a href="/#contact" className="font-semibold text-brand-700 hover:underline">contact form</a>.</>
                : <>Ask your organization administrator, or contact AccessHub from the <a href="/#contact" className="font-semibold text-brand-700 hover:underline">contact form</a>.</>}
            </p>
          </section>
        </div>

        <p className="hidden border-t border-line px-5 py-3 text-center text-xs text-fg-subtle sm:block">
          Press F1 or ? on any page to open help · Esc to close
        </p>
      </aside>
    </div>,
    document.body,
  );
};

export default HelpPanel;
