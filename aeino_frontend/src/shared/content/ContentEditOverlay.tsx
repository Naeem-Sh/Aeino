/**
 * ContentEditOverlay — the public half of the Content Studio "live shadow" editor.
 *
 * When the public app is loaded inside the admin iframe with `?__contentEdit=1`,
 * this overlay makes every piece of editable copy clickable: it matches each
 * rendered text node against the known content values (from GET /api/content/site),
 * outlines the matches, and on click posts the matched content key to the admin
 * parent window. Because the iframe renders the REAL page, a modal opened inside
 * it reveals its own copy, which the MutationObserver picks up automatically — so
 * modal strings are editable with no special handling.
 *
 * Value-matching (rather than instrumenting every t() call site) keeps the public
 * pages untouched. Interpolated values (containing `{{…}}`) and exact duplicates
 * can't be uniquely pinned this way — those remain editable via the admin's list
 * view, which is the universal fallback.
 */

import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { publicApi } from "@api/client";
import { contentParentOrigin, isContentEditMode } from "./previewMode";

const MARK_ATTR = "data-aeino-content-key";

interface SiteContentOut {
  values: Record<string, string>;
}

function normalize(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

export default function ContentEditOverlay() {
  const enabled = isContentEditMode();
  const queryClient = useQueryClient();

  const { data } = useQuery({
    queryKey: ["content", "site"],
    queryFn: () => publicApi.get<SiteContentOut>("/content/site").then((r) => r.data),
    enabled,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (!enabled || !data?.values) return;

    const parent = contentParentOrigin();
    const postTarget = parent ?? "*";

    // Build a value→key index, skipping interpolated values (can't match rendered
    // text) and keeping the first key on duplicate values.
    const valueToKey = new Map<string, string>();
    for (const [key, value] of Object.entries(data.values)) {
      if (value.includes("{{") || value.includes("{disclaimer}")) continue;
      const norm = normalize(value);
      if (norm.length < 2) continue;
      if (!valueToKey.has(norm)) valueToKey.set(norm, key);
    }

    function mark(el: HTMLElement, key: string) {
      if (el.getAttribute(MARK_ATTR) === key) return;
      el.setAttribute(MARK_ATTR, key);
      el.style.outline = "2px dashed rgba(37,99,235,0.7)";
      el.style.outlineOffset = "2px";
      el.style.cursor = "pointer";
      el.style.borderRadius = "3px";
    }

    function scan() {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let node = walker.nextNode();
      while (node) {
        const raw = node.textContent ?? "";
        const norm = normalize(raw);
        const key = norm ? valueToKey.get(norm) : undefined;
        const parent = node.parentElement;
        if (key && parent && parent.getAttribute(MARK_ATTR) !== key) {
          mark(parent, key);
        }
        node = walker.nextNode();
      }
    }

    // Capture-phase click: intercept a marked element, block navigation/actions,
    // and tell the admin parent which key was selected.
    //
    // Unmarked clicks still fall through on purpose — the editor's whole premise
    // is that opening a real modal reveals its keyed copy, so ordinary buttons
    // must keep working. What must NOT fall through is anything that commits:
    // admin.aeino.ir and aeino.ir share a registrable domain, so this frame is
    // same-site and carries the operator's own guest session *and* the
    // SameSite=strict CSRF cookie. A stray click here is a real, authenticated
    // write against their own account, on pages that move money. Submits and
    // link navigations are blocked outright; nothing about revealing copy needs
    // either of them.
    function onClick(e: MouseEvent) {
      const el = e.target as HTMLElement | null;
      const target = el?.closest(`[${MARK_ATTR}]`);
      if (!target) {
        const commits = el?.closest('a[href], button[type="submit"], input[type="submit"]');
        if (commits) {
          e.preventDefault();
          e.stopPropagation();
        }
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      const key = target.getAttribute(MARK_ATTR);
      if (key) window.parent.postMessage({ type: "aeino:content:select", key }, postTarget);
    }

    // Belt and braces: a form can also be submitted by Enter in a text field,
    // which never produces a click on the submit control.
    function onSubmit(e: Event) {
      e.preventDefault();
      e.stopPropagation();
    }

    // Parent asks us to re-pull after a save.
    function onMessage(e: MessageEvent) {
      if (parent !== null && e.origin !== parent) return;
      if (e.data?.type === "aeino:content:refresh") {
        void queryClient.invalidateQueries({ queryKey: ["content", "site"] });
      }
    }

    scan();
    const observer = new MutationObserver(() => scan());
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
    document.addEventListener("click", onClick, true);
    document.addEventListener("submit", onSubmit, true);
    window.addEventListener("message", onMessage);
    document.documentElement.setAttribute("data-aeino-content-edit", "1");

    // Announce readiness so the admin can tell a live preview from a refused frame.
    window.parent.postMessage({ type: "aeino:content:ready" }, postTarget);

    return () => {
      observer.disconnect();
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("submit", onSubmit, true);
      window.removeEventListener("message", onMessage);
    };
  }, [enabled, data, queryClient]);

  return null;
}
