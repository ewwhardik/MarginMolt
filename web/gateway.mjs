// Same-origin interface for the hosted research engine.
import page from "./page.mjs";
const engine = "https://marginmolt.niktan.workers.dev";
export default {
  async fetch(request) {
    const url = new URL(request.url);
    const headers = {"cache-control":"no-store","x-content-type-options":"nosniff","referrer-policy":"no-referrer","x-frame-options":"DENY"};
    if (url.pathname === "/" && request.method === "GET")
      return new Response(page, {headers:{...headers,"content-type":"text/html; charset=utf-8","content-security-policy":"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"}});
    if (!/^\/api\/(state|export|start|reset|stop|watch|review)$/.test(url.pathname))return new Response(null,{status:404});
    if (request.method==="POST" && request.headers.get("origin")!==url.origin)return new Response(null,{status:403});
    const forward=new Headers();
    if(request.headers.has("content-type"))forward.set("content-type",request.headers.get("content-type"));
    const cookieName=url.searchParams.get("sample")==="1"?"__Host-mm-sample":"__Host-mm";
    const cookie=request.headers.get("cookie")?.match(new RegExp("(?:^|;\\s*)"+cookieName+"=([0-9a-f-]{36})(?:;|$)"))?.[1];
    if(cookie)forward.set("cookie","__Host-mm="+cookie);
    if(request.method==="POST")forward.set("origin",engine);
    const response=await fetch(engine+url.pathname,{method:request.method,headers:forward,body:request.body,redirect:"manual"});
    const result=new Response(response.body,response);
    const issued=result.headers.get("set-cookie");
    if(issued)result.headers.set("set-cookie",issued.replace(/^__Host-mm=/,cookieName+"="));
    for(const [key,value] of Object.entries(headers))result.headers.set(key,value);
    return result;
  }
};
