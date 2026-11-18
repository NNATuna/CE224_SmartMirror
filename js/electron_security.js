"use strict";

function sameOrigin (url, expected) {
	try { return new URL(url).origin === new URL(expected).origin; } catch { return false; }
}

function allowPermission (permission, requestingUrl, expected, details = {}) {
	if (!sameOrigin(requestingUrl, expected) || permission !== "media") return false;
	// The UI captures images; audio input stays in the Python backend.
	const types = details.mediaTypes || (details.mediaType ? [details.mediaType] : []);
	return types.length > 0 && types.every((type) => type === "video");
}

module.exports = { sameOrigin, allowPermission };
