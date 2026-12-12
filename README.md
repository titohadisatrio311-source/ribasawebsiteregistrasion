# Lomba 17 — Sistem Pendaftaran Lomba Warga

Aplikasi Flask + HTML/CSS/JavaScript + Supabase PostgreSQL (direct connection).

## Fitur
- Login dan registrasi akun warga.
- Role: `admin`, `panitia`, `warga`.
- Warga melihat informasi/lomba dan mendaftar tanpa approval panitia/admin.
- Pendaftaran langsung tercatat sebagai peserta; tidak ada deadline.
- Kategori usia dihitung otomatis dari tanggal lahir: 3–5, 6–9, 10–15, Remaja 16–25, Dewasa ≥26.
- Admin memverifikasi akun, mengubah role warga menjadi panitia, mengelola lomba/informasi/peserta.
- Panitia mengelola lomba dan data peserta.
- Desain responsif bernuansa merah-putih 17 Agustus.

## 1. Persiapan
Disarankan Python 3.10+ dan PostgreSQL Supabase.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate
pip install -r requirements.txt
```

Salin `.env.example` menjadi `.env`, lalu isi `DATABASE_URL` dan `SECRET_KEY`.
Di Windows PowerShell, jika belum punya perintah `cp`:
```powershell
Copy-Item .env.example .env
```

## 2. Supabase direct connection
1. Buka Supabase Dashboard → Project Settings → Database.
2. Pilih Connection string → URI → **Direct connection**.
3. Salin URI dan ganti password database dengan password project Anda.
4. Tempel ke `DATABASE_URL` di `.env`.
5. Direct connection biasanya menggunakan port `5432` dan SSL. Jika jaringan/ISP Anda tidak mendukung IPv6 dan direct host tidak dapat diakses, gunakan Supabase Session Pooler sebagai alternatif; aplikasi ini memakai driver PostgreSQL standar sehingga URI pooler juga dapat dipakai.

Jangan pernah mengunggah `.env` ke GitHub. Rotasi password database jika pernah terlanjur terekspos.

## 3. Jalankan
```bash
python app.py
```
Tabel dibuat otomatis saat aplikasi pertama kali dijalankan (`INIT_DB=true`).
Buka http://127.0.0.1:5000

## 4. Membuat admin pertama
Registrasi dari website selalu membuat role `warga` (tidak bisa memilih role sendiri).
Setelah mendaftar, jalankan sekali di SQL Editor Supabase:

```sql
UPDATE users
SET role = 'admin', is_verified = TRUE
WHERE email = 'email-admin-anda@example.com';
```

Login kembali dengan akun tersebut. Admin dapat memverifikasi akun warga dan mengubah role.

## 5. Alur penggunaan
- Warga registrasi → admin memverifikasi akun → warga login → pilih lomba → isi nama peserta dan tanggal lahir → langsung terdaftar.
- Admin/panitia dapat menambah dan mengedit lomba.
- Admin dapat membuat informasi/pengumuman.
- Admin/panitia dapat melihat, mengedit, dan menghapus data peserta.
- Admin mengubah role warga menjadi panitia melalui menu Pengguna.

## Catatan keamanan & produksi
Starter project ini sudah menggunakan password hashing, parameterized SQL, session cookie HTTPOnly/SameSite, dan pembatasan akses berdasarkan role. Sebelum dipakai publik, tambahkan CSRF protection (misalnya Flask-WTF), rate limiting untuk login, validasi email/nomor HP yang lebih ketat, backup database, audit log, dan HTTPS. Atur `COOKIE_SECURE=true` saat sudah berjalan di HTTPS. Untuk produksi, gunakan WSGI server seperti Gunicorn/Waitress, bukan Flask development server.


## Update kolom tanggal lahir
Versi ini menambahkan `birth_date` pada tabel `users`. Saat aplikasi dijalankan dengan `INIT_DB=true`, fungsi `init_db()` otomatis menjalankan:
```sql
ALTER TABLE users ADD COLUMN IF NOT EXISTS birth_date DATE;
```
Jadi database Supabase yang sudah memiliki tabel dari versi sebelumnya tidak perlu dihapus. Akun lama akan memiliki tanggal lahir kosong; isi tanggal lahir saat mendaftar lomba atau lengkapi datanya melalui pengembangan halaman profil berikutnya.


## Pendataan peserta per lomba
Menu Peserta pada dashboard admin/panitia sekarang menampilkan daftar peserta yang dikelompokkan per lomba, beserta jumlah peserta, pencarian, edit/hapus, cetak daftar per lomba, dan ekspor CSV per lomba. Aplikasi tidak membuat bagan otomatis; bagan tetap disusun manual oleh panitia setelah pemeriksaan peserta secara langsung.
\n\nUpdate pendataan: daftar peserta kini dikelompokkan bertingkat berdasarkan lomba lalu kategori usia. Setiap kategori memiliki tabel peserta terpisah; tombol cetak mencetak semua kategori untuk satu lomba, sedangkan CSV tetap berisi seluruh peserta lomba dengan kolom kategori usia.\n