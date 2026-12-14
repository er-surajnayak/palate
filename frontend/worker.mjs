import app from './.open-next/worker.js';
import { handleStaging } from './staging-gateway.mjs';

const worker = {
  fetch(request, env, context) {
    return handleStaging(request, env, (incoming) => app.fetch(incoming, env, context));
  },
};

export default worker;
