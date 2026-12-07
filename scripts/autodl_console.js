// AutoDL console helper (profiles/autodl.md section 7.y). Paste this file into the browser tool's JavaScript
// runner in the logged-in https://www.autodl.com/console tab, then call one helper, for example:
//   await autodl.list()           instances: uuid, name, status, region, GPU model, idle/all GPUs on the host, SSH port
//   await autodl.powerOff(uuid)   stops the instance and its GPU billing
//   await autodl.powerOn(uuid)    bills from the first second and restarts the 15-day release clock; answer
//                                 "is a GPU free?" from list()'s idle count, never by trying to boot
// Request shapes as used against the live console in 2026-09/10. The page's own token authorizes each call and
// never leaves the page: only the fields above are returned, never the token, passwords or login commands.
window.autodl = (() => {
  const token = () => {
    const value = localStorage.getItem('token');
    if (!value) throw new Error('NOT_LOGGED_IN: open the AutoDL console in this tab and sign in first');
    return value;
  };
  const post = async (path, body) => {
    const response = await fetch('/api/v1/' + path, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'Authorization': token()},
      body: JSON.stringify(body),
    });
    // a failed call must not read as success: a power-off that failed keeps billing
    if (!response.ok) throw new Error(`HTTP_${response.status}: ${path}`);
    let reply;
    try { reply = await response.json(); } catch (e) { throw new Error(`NOT_JSON (HTTP ${response.status}): ${path}`); }
    if (!reply || typeof reply !== 'object' || Array.isArray(reply)) throw new Error(`UNEXPECTED_REPLY: ${path}`);
    return reply;
  };
  const PAGE = 50;
  const row = x => ({
    uuid: x.uuid, name: x.name || x.instance_name, status: x.status, region: x.region_name,
    gpu: x.snapshot_gpu_alias_name || x.gpu_name, gpus_idle_of_all: `${x.gpu_idle_num}/${x.gpu_all_num}`,
    ssh_port: x.ssh_port,
  });
  // ok is the API's own success code; confirm a power change with list() before trusting it
  const verdict = j => JSON.stringify({ok: j.code === 'Success', code: j.code, msg: j.msg});
  return {
    async list() {
      const j = await post('instance', {date_from: '', date_to: '', page_index: 1, page_size: PAGE, status: [],
                                        charge_type: []});
      // an expired login or a refusal can come back as HTTP 200 with its own code, and an empty list would then read
      // as "nothing is billing" (Google's review of 96eacf3e): only the success code with a real list is an answer
      if (j.code !== 'Success') throw new Error(`API_${j.code || 'NO_CODE'}: ${j.msg || 'instance'}`);
      const rows = j.data && (j.data.list ?? j.data.result_list);
      if (!Array.isArray(rows)) throw new Error('UNEXPECTED_LIST: instance');
      const total = j.data.total ?? j.data.total_count ?? j.data.result_total ?? null;
      // more instances than one page: say so rather than hide billing machines on later pages; a full page with no
      // total may hide more
      return JSON.stringify({code: j.code, n: rows.length, total,
                             truncated: total !== null ? rows.length < total : rows.length >= PAGE,
                             instances: rows.map(row)});
    },
    async powerOff(uuid) { return verdict(await post('instance/power_off', {instance_uuid: uuid})); },
    async powerOn(uuid) { return verdict(await post('instance/power_on', {instance_uuid: uuid})); },
  };
})();
