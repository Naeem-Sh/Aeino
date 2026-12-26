/**
 * Keeps the Content Studio's preview params on the URL as the framed page
 * navigates.
 *
 * Inside the Studio's iframe the operator clicks around a real page — and every
 * client-side navigation rewrites the URL without the `__contentEdit` params
 * the admin put there. Preview mode itself survives that (the flag is latched
 * at load), but the URL would no longer describe the state the page is in: a
 * reload, an "open in new tab", or anything else that re-enters the app from
 * that address would come back as an ordinary visit, drop out of preview, and
 * bounce off the very gates preview exists to relax.
 *
 * So after each navigation the params are written back with `replace`, which
 * adds no history entry and leaves the operator's back button behaving exactly
 * as it did.
 */

import { useEffect } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import {
  CONTENT_EDIT_PARAM,
  CONTENT_PARENT_PARAM,
  contentParentParam,
  isContentEditMode,
} from "./previewMode";

export default function ContentPreviewRouteSync() {
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (!isContentEditMode()) return;
    const params = new URLSearchParams(location.search);
    if (params.has(CONTENT_EDIT_PARAM)) return;

    params.set(CONTENT_EDIT_PARAM, "1");
    const parent = contentParentParam();
    if (parent) params.set(CONTENT_PARENT_PARAM, parent);
    navigate(
      { pathname: location.pathname, search: `?${params.toString()}`, hash: location.hash },
      { replace: true, state: location.state },
    );
  }, [location, navigate]);

  return null;
}
