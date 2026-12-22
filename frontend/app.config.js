/**
 * Extends app.json (2026-12-21): Android push needs Firebase's google-services.json. The build uses it from the
 * GOOGLE_SERVICES_JSON file variable on EAS (eas env:create --type file), else ./google-services.json when present.
 * Without either the app builds and runs, but Android phones cannot get a push token.
 */
const fs = require("fs");
const path = require("path");

module.exports = ({ config }) => {
  const local = path.join(__dirname, "google-services.json");
  const file = process.env.GOOGLE_SERVICES_JSON || (fs.existsSync(local) ? "./google-services.json" : undefined);
  return { ...config, android: { ...config.android, ...(file ? { googleServicesFile: file } : {}) } };
};
