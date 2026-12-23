/**
 * App-wide help. The Help button in the header (or F1, or "?") opens a panel
 * about where the user is: the page (from the URL), its tab or view (pages
 * report it with useHelpPage), and what they have selected or opened
 * (useHelpFocus). Content lives in helpContent.js, filtered by role.
 */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext';
import { getUserModules } from '../../utils/modules';
import { helpRoleOf, resolveHelpRoute } from './helpRoutes';
import HelpPanel from './HelpPanel';

const HelpApi = createContext(null);
const HelpOpen = createContext(false);

const NOOP_API = {
  openHelp: () => {}, closeHelp: () => {}, toggleHelp: () => {},
};

const isTyping = (el) => {
  if (!el) return false;
  const tag = el.tagName;
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
};

// Add or replace an entry by token, keeping its place in the list
const upsert = (list, entry) => {
  const i = list.findIndex((e) => e.token === entry.token);
  if (i === -1) return [...list, entry];
  const next = list.slice();
  next[i] = entry;
  return next;
};

export const HelpProvider = ({ children }) => {
  const { pathname } = useLocation();
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState(null); // a topic asked for explicitly: { topic, section }
  const [pages, setPages] = useState([]);     // page refinements: { token, topic, section, subsection, goSection }
  const [focus, setFocus] = useState([]);     // selections / open dialogs: { token, key, data }
  const [orgNav, setOrgNav] = useState(null); // the organization page's sections: { token, sections, go }

  const api = useMemo(() => ({
    openHelp: (topic) => { setTarget(topic && topic.topic ? topic : null); setOpen(true); },
    closeHelp: () => setOpen(false),
    toggleHelp: () => { setTarget(null); setOpen((v) => !v); },
    registerPage: (entry) => setPages((list) => upsert(list, entry)),
    unregisterPage: (token) => setPages((list) => list.filter((e) => e.token !== token)),
    pushFocus: (entry) => setFocus((list) => upsert(list, entry)),
    popFocus: (token) => setFocus((list) => list.filter((e) => e.token !== token)),
    registerOrgNav: (entry) => setOrgNav(entry),
    unregisterOrgNav: (token) => setOrgNav((cur) => (cur?.token === token ? null : cur)),
  }), []);

  // Moving to another page shows that page's help
  useEffect(() => { setTarget(null); }, [pathname]);

  // F1 anywhere, or "?" when not typing
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'F1') {
        e.preventDefault();
        api.toggleHelp();
      } else if (e.key === '?' && !e.ctrlKey && !e.metaKey && !e.altKey && !isTyping(e.target)) {
        e.preventDefault();
        api.openHelp();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [api]);

  const route = useMemo(() => resolveHelpRoute(pathname), [pathname]);
  const page = pages[pages.length - 1] || null;
  const here = useMemo(() => (page
    ? { topic: page.topic || route.topic, section: page.section ?? route.section, subsection: page.subsection }
    : route), [page, route]);

  const role = helpRoleOf(user);
  const modules = useMemo(() => getUserModules(user), [user]);
  const onClose = useCallback(() => setOpen(false), []);

  return (
    <HelpApi.Provider value={api}>
      <HelpOpen.Provider value={open}>
        {children}
        <HelpPanel
          open={open}
          onClose={onClose}
          here={here}
          target={target}
          page={page}
          focus={focus[focus.length - 1] || null}
          orgNav={orgNav}
          role={role}
          user={user}
          modules={modules}
          pathname={pathname}
        />
      </HelpOpen.Provider>
    </HelpApi.Provider>
  );
};

/** openHelp(), openHelp({ topic, section }), closeHelp(), toggleHelp() */
export const useHelp = () => useContext(HelpApi) || NOOP_API;

export const useHelpIsOpen = () => useContext(HelpOpen);

const useToken = () => {
  const ref = useRef(null);
  if (!ref.current) ref.current = {};
  return ref.current;
};

/**
 * A page says which topic, tab and sub-tab it is showing, when the URL alone
 * doesn't tell. goSection(id) / goSubsection(id) let the guide switch them.
 */
export const useHelpPage = ({ topic, section, subsection, goSection, goSubsection } = {}) => {
  const api = useContext(HelpApi);
  const token = useToken();
  const goRef = useRef({ goSection, goSubsection });
  goRef.current = { goSection, goSubsection };
  const canGo = typeof goSection === 'function';
  const canGoSub = typeof goSubsection === 'function';

  useEffect(() => {
    if (!api) return;
    api.registerPage({
      token, topic, section, subsection,
      goSection: canGo ? (id) => goRef.current.goSection?.(id) : null,
      goSubsection: canGoSub ? (id) => goRef.current.goSubsection?.(id) : null,
    });
  }, [api, token, topic, section, subsection, canGo, canGoSub]);

  useEffect(() => () => api?.unregisterPage(token), [api, token]);
};

/**
 * Something selected or open on the page (FOCUS key in helpContent.js), shown
 * first in the panel while `active` is true.
 */
export const useHelpFocus = (key, active = true, data = null) => {
  const api = useContext(HelpApi);
  const token = useToken();
  const dataKey = JSON.stringify(data);

  useEffect(() => {
    if (!api || !active || !key) return undefined;
    api.pushFocus({ token, key, data: JSON.parse(dataKey) });
    return () => api.popFocus(token);
  }, [api, token, key, active, dataKey]);
};

/**
 * The organization page's sections, so the guide can list them and jump to one.
 * sections: [{ id, label, hint, icon, group }], go(tabId, subTabId)
 */
export const useHelpOrgNav = (nav) => {
  const api = useContext(HelpApi);
  const token = useToken();
  const ref = useRef(nav);
  ref.current = nav;
  const key = nav ? nav.sections.map((s) => s.id).join(',') : '';

  useEffect(() => {
    if (!api || !key) return undefined;
    api.registerOrgNav({
      token,
      sections: ref.current.sections,
      go: (...args) => ref.current?.go(...args),
    });
    return () => api.unregisterOrgNav(token);
  }, [api, token, key]);
};
