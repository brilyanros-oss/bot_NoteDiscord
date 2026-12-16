"""
Bot Discord: Pencatat Otomatis (Todo / Kontak WA / Note Ngawur)
----------------------------------------------------------------
Cara kerja:
1. Kamu menulis pesan di SATU channel input (misal #catatan-masuk).
2. Bot membaca KATA PERTAMA di pesan kamu (tanpa titik dua):
     - "todo ..."    -> dibuat post baru di Forum Channel dengan tag "To-do"
     - "kontak ..."  -> dibuat post baru dengan tag "Kontak WA", isi otomatis
                         diubah jadi link https://wa.me/... yang bisa diklik
     - "note ..."    -> dibuat post baru dengan tag "Note Ngawur"
     - "done ..."    -> cari post To-do yang judulnya mengandung kata setelah
                         "done", lalu pindahkan tag-nya ke "Selesai"
                         (contoh: ketik "done beli bahan" untuk menyelesaikan
                         tugas "beli bahan proposal")
     - selain kata kunci di atas -> otomatis dianggap "Note Ngawur"
3. Pesan asli kamu di channel input akan dihapus otomatis (biar channel
   input tetap bersih, cukup 1 tempat nulis) dan bot kasih reaksi ✅
   sebentar sebagai konfirmasi sebelum menghapusnya.
4. Cara lain menandai todo selesai: react pesan PERTAMA di dalam post forum
   (pesan pembuka thread) dengan emoji ✅. Bot otomatis mengganti tag
   dari "To-do" menjadi "Selesai".
5. Waktu post dibuat TIDAK perlu kamu tulis manual - Discord otomatis
   menyimpan & menampilkannya (muncul saat hover di atas waktu post).

SETUP WAJIB SEBELUM MENJALANKAN
--------------------------------
1. Buat Forum Channel di server (klik + > Forum).
2. Di pengaturan Forum Channel > Tags, buat 4 tag dengan nama PERSIS:
       To-do
       Kontak WA
       Note Ngawur
       Selesai
   (emoji di tag boleh bebas, nama teksnya yang harus persis sama)
3. Buat 1 Text Channel biasa sebagai channel input, misal #catatan-masuk.
4. Buat Bot Application di https://discord.com/developers/applications
     - Bot > Reset Token > simpan token-nya (JANGAN dibagikan ke siapapun)
     - Di tab "Bot", aktifkan "MESSAGE CONTENT INTENT" (wajib)
     - Di tab "OAuth2 > URL Generator": centang "bot", lalu di Bot
       Permissions centang: View Channels, Send Messages,
       Manage Messages, Create Public Threads, Send Messages in Threads,
       Read Message History, Add Reactions
     - Buka URL yang dihasilkan, invite bot ke server kamu
5. Isi CONFIG di bawah ini dengan ID channel kamu (klik kanan channel di
   Discord > Copy Channel ID; aktifkan Developer Mode dulu di
   Settings > Advanced jika menu itu belum muncul).
6. Install dependency:  pip install -U discord.py
7. Set token sebagai environment variable (lebih aman daripada taruh di
   kode langsung):   export DISCORD_BOT_TOKEN="token_kamu_disini"
8. Jalankan:   python bot.py
"""

import os
import re
import discord

# ======================= CONFIG - ISI BAGIAN INI ==========================
INPUT_CHANNEL_ID = 1582843252724334765      # ID channel tempat kamu nulis
FORUM_CHANNEL_ID = 1582840342162440222      # ID forum channel tujuan

TAG_TODO = "To-do"
TAG_WA = "Kontak WA"
TAG_NOTE = "Note Ngawur"
TAG_DONE = "Selesai"

BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "TARUH_TOKEN_DI_SINI_JIKA_TIDAK_PAKAI_ENV")
# ============================================================================

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.reactions = True

client = discord.Client(intents=intents)


def get_tag(forum: discord.ForumChannel, name: str):
    """Cari objek ForumTag berdasarkan nama (case-insensitive)."""
    for tag in forum.available_tags:
        if tag.name.strip().lower() == name.strip().lower():
            return tag
    return None


def normalize_wa_number(raw: str) -> str:
    """Ubah nomor HP ke format internasional tanpa + untuk link wa.me."""
    digits = re.sub(r"[^0-9]", "", raw)
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    return digits


def parse_kontak_message(body: str):
    """
    Format yang didukung (tanpa titik dua, tinggal setelah kata 'kontak'):
      kontak Nama Orang - 08123456789
      kontak Nama Orang 08123456789
      kontak 08123456789
    Mengembalikan (judul_post, isi_post)
    """
    body = body.strip()

    if "-" in body:
        name_part, number_part = body.split("-", 1)
    else:
        match = re.search(r"(\+?\d[\d\s-]{6,})$", body)
        if match:
            number_part = match.group(1)
            name_part = body[: match.start()]
        else:
            name_part, number_part = body, body

    name_part = name_part.strip() or "Tanpa Nama"
    number = normalize_wa_number(number_part)
    link = f"https://wa.me/{number}" if number else "(nomor tidak terbaca, cek formatnya)"

    title = f"{name_part}"
    content = f"**{name_part}**\n{link}"
    return title, content


@client.event
async def on_ready():
    print(f"Bot aktif sebagai {client.user}")


async def find_open_todo_thread(forum: discord.ForumChannel, keyword: str):
    """Cari thread berTag To-do (belum Selesai) yang judulnya mengandung keyword."""
    keyword_lower = keyword.strip().lower()
    todo_tag = get_tag(forum, TAG_TODO)

    candidates = list(forum.threads)  # thread aktif (belum di-archive)
    try:
        async for thread in forum.archived_threads(limit=100):
            candidates.append(thread)
    except discord.Forbidden:
        pass

    for thread in candidates:
        tag_ids = [t.id for t in thread.applied_tags]
        is_todo = (todo_tag is None) or (todo_tag.id in tag_ids)
        if is_todo and keyword_lower in thread.name.lower():
            return thread
    return None


@client.event
async def on_message(message: discord.Message):
    # Abaikan pesan dari bot sendiri (termasuk bot lain)
    if message.author.bot:
        return
    # Hanya proses pesan di channel input yang sudah ditentukan
    if message.channel.id != INPUT_CHANNEL_ID:
        return
    if not message.content.strip():
        return

    forum = client.get_channel(FORUM_CHANNEL_ID)
    if forum is None or not isinstance(forum, discord.ForumChannel):
        await message.channel.send(
            "⚠️ FORUM_CHANNEL_ID belum diatur dengan benar di konfigurasi bot.",
            delete_after=10,
        )
        return

    text = message.content.strip()
    first_word, _, rest = text.partition(" ")
    keyword = first_word.strip().lower()
    rest = rest.strip()

    try:
        # --- Perintah "done <kata kunci judul tugas>" -> pindah ke tag Selesai ---
        if keyword == "done":
            if not rest:
                await message.channel.send(
                    "⚠️ Tulis juga nama tugasnya, contoh: done beli bahan proposal",
                    delete_after=8,
                )
                return

            thread = await find_open_todo_thread(forum, rest)
            if thread is None:
                await message.channel.send(
                    f"⚠️ Tidak ketemu tugas To-do yang cocok dengan '{rest}'.",
                    delete_after=8,
                )
                return

            todo_tag = get_tag(forum, TAG_TODO)
            done_tag = get_tag(forum, TAG_DONE)
            new_tags = [t for t in thread.applied_tags if not todo_tag or t.id != todo_tag.id]
            if done_tag and done_tag.id not in [t.id for t in new_tags]:
                new_tags.append(done_tag)
            await thread.edit(applied_tags=new_tags)
            await thread.send("✅ Ditandai selesai.")
            await message.add_reaction("✅")
            await message.delete(delay=2)
            return

        # --- Perintah pembuatan post baru ---
        if keyword == "todo":
            title = (rest or "Tugas baru")[:90]
            content = rest or "Tugas baru"
            tag = get_tag(forum, TAG_TODO)

        elif keyword == "kontak":
            title, content = parse_kontak_message(rest)
            title = title[:90]
            tag = get_tag(forum, TAG_WA)

        elif keyword == "note":
            title = (rest or "Catatan")[:90]
            content = rest or "Catatan"
            tag = get_tag(forum, TAG_NOTE)

        else:
            # Tidak ada kata kunci yang cocok -> otomatis dianggap Note Ngawur
            title = text[:90]
            content = text
            tag = get_tag(forum, TAG_NOTE)

        await forum.create_thread(
            name=title,
            content=content,
            applied_tags=[tag] if tag else [],
        )

        # Konfirmasi singkat lalu hapus pesan asli biar channel input tetap kosong
        await message.add_reaction("✅")
        await message.delete(delay=2)

    except discord.Forbidden:
        await message.channel.send(
            "⚠️ Bot tidak punya izin yang cukup (cek permission di server).",
            delete_after=10,
        )
    except Exception as e:  # noqa: BLE001
        await message.channel.send(f"⚠️ Gagal memproses: {e}", delete_after=10)


@client.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
    # Hanya proses reaksi ✅, dan abaikan reaksi dari bot sendiri
    if str(payload.emoji) != "✅" or payload.user_id == client.user.id:
        return

    channel = client.get_channel(payload.channel_id)
    if channel is None or not isinstance(channel, discord.Thread):
        return
    if channel.parent_id != FORUM_CHANNEL_ID:
        return

    # Hanya hitung reaksi di pesan PEMBUKA thread (pesan pertama = ID sama dengan thread ID)
    if payload.message_id != channel.id:
        return

    forum = channel.parent
    todo_tag = get_tag(forum, TAG_TODO)
    done_tag = get_tag(forum, TAG_DONE)
    if not done_tag:
        return

    current_tags = [t for t in channel.applied_tags if t.id != (todo_tag.id if todo_tag else None)]
    if done_tag.id not in [t.id for t in current_tags]:
        current_tags.append(done_tag)

    await channel.edit(applied_tags=current_tags)
    await channel.send("✅ Ditandai selesai.")


if __name__ == "__main__":
    if BOT_TOKEN == "TARUH_TOKEN_DI_SINI_JIKA_TIDAK_PAKAI_ENV":
        print("ERROR: Set dulu BOT_TOKEN via environment variable DISCORD_BOT_TOKEN,")
        print("       atau isi langsung di variabel BOT_TOKEN pada file ini.")
    else:
        client.run(BOT_TOKEN)
