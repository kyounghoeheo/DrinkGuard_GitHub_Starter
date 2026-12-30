// 인터넷 주소는 서버를 켤 때마다 바뀐다. 열어 둔 QR 화면도 새 주소를 따라가도록 3초마다 다시 가져온다.

async function follow() {
  try {
    const page = await (await fetch(location.pathname)).text();
    const next = new DOMParser().parseFromString(page, "text/html").querySelector("body.table");
    if (next && next.innerHTML !== document.body.innerHTML) document.body.replaceWith(next);
  } catch {
    // 서버가 꺼져 있으면 그대로 두고 다시 물어본다
  }
  setTimeout(follow, 3000);
}
setTimeout(follow, 3000);
