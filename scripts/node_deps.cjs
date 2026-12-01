const path = require('node:path');
const { createRequire } = require('node:module');

function loadDependency(name) {
  const modules = process.env.JOBDEVELOP_NODE_MODULES;
  const loaders = [
    ...(modules ? [createRequire(path.resolve(modules, '_jobflow.cjs'))] : []),
    require,
    createRequire(path.resolve(process.cwd(), '_jobflow.cjs'))
  ];
  for (const load of loaders) {
    let resolved;
    try {
      resolved = load.resolve(name);
    } catch (error) {
      if (error.code !== 'MODULE_NOT_FOUND') throw error;
      continue;
    }
    return load(resolved);
  }
  throw new Error(`找不到 ${name}，请安装该模块或设置 JOBDEVELOP_NODE_MODULES。`);
}

module.exports = { loadDependency };
