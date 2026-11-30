const path = require("node:path");
const { loadEnvFile } = require("node:process");

try {
	loadEnvFile(path.resolve(__dirname, "../.env"));
} catch (error) {
	if (error.code !== "ENOENT") throw error;
}
