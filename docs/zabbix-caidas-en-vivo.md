# Connecting Zabbix to the live outages (phase 1)

This guide sets up Zabbix and the VM so that the program can show down clients on its map by itself.

The program only **reads** from Zabbix. Every 60 seconds it asks which client hosts have the «Unavailable by ICMP ping» trigger in problem, and it never writes anything to Zabbix. Nothing on the OLT or on the clients' equipment needs to change.

The menu names below are those of Zabbix 6.0 / 6.4 / 7.0. Where a version differs, the step says so.

---

## Step 0. Check two things first

1. **Your Zabbix version.** It is at the bottom of any Zabbix page, or in *Reports → System information*. It decides how the token is sent. The program tries both ways on its own, but it is good to know.
2. **The exact name of the "client down" trigger.**
   1. Go to *Data collection → Hosts*. In 6.0 it is *Configuration → Hosts*.
   2. Open a client host, for example «C20810 Casa Pellas Chinandega ID245030 - INTER», and click **Triggers**.
   3. Look for the one that fires when the client stops answering ping. It is usually **«Unavailable by ICMP ping»**.
   4. If yours has another name, write it down. It goes in `ZABBIX_TRIGGER` in step 6.

---

## Step 1. A role that can only read triggers through the API

This limits the program's user to one single read method, even if its token leaks.

1. Go to *Users → User roles → **Create user role***.
2. Fill in:
   - **Name:** `FiberBudget API`
   - **User type:** `User`
   - **Access to UI elements:** Zabbix 7.0 requires at least one. Check only **Monitoring → Problems**: it is read-only, and it only shows what step 2 allows. Uncheck everything else, and uncheck **Default access to new UI elements**. The program does not use the web interface.
   - **Access to API:** ✔ **Enabled**
   - **API methods:** choose **Allow list** and type `trigger.get`.
   - **Access to actions:** uncheck everything.
3. Click **Add**.

> If your version has no API method list (Zabbix older than 5.4), skip this step and use the role «User role» in step 3.

## Step 2. A user group with Read access only

1. Go to *Users → User groups → **Create user group***.
2. **User group** tab:
   - **Group name:** `FiberBudget lectura`
   - **Frontend access:** `System default`
   - **Enabled:** ✔
3. **Host permissions** tab. In Zabbix 6.0 it is called **Permissions**.
   1. Click **Select** and choose **all the host groups**. The clients are not all in groups: only clients with many sites have one, and the others sit in general groups. With all groups the program can see every client.
   2. Choose **Read**. Never *Read-write*.
   3. Click **Add**.
4. Click **Add** to save the group.

## Step 3. The program's user

1. Go to *Users → Users → **Create user***.
2. **User** tab:
   - **Username:** `fiberbudget`
   - **Groups:** `FiberBudget lectura`
   - **Password:** a long random one. Nobody will type it, but Zabbix asks for one.
3. **Permissions** tab:
   - **Role:** `FiberBudget API` (from step 1).
4. **Media** tab: leave it empty. This user does not receive alerts.
5. Click **Add**.

## Step 4. The API token

1. Go to *Users → API tokens → **Create API token***. In Zabbix 6.0 it is under *Administration → General → API tokens*, or in the user's own menu.
2. Fill in:
   - **Name:** `FiberBudget VM`
   - **User:** `fiberbudget`
   - **Set expiration date and time:** optional. Without an expiration, remember to revoke the token if the VM changes.
   - **Enabled:** ✔
3. Click **Add**. **Copy the token now: Zabbix shows it only once.**
4. Keep it only on the VM, in `.env` (step 6). Do not send it by chat or email, and do not put it in git.

## Step 5. Test from the VM that it answers

On the VM, from a terminal, change `<ZABBIX>` and `<TOKEN>`:

```bash
curl -s -X POST "http://<ZABBIX>/api_jsonrpc.php" \
  -H "Content-Type: application/json-rpc" \
  -H "Authorization: Bearer <TOKEN>" \
  -d '{"jsonrpc":"2.0","method":"trigger.get","params":{"output":["description","lastchange"],"filter":{"value":1},
       "search":{"description":"Unavailable by ICMP ping"},"monitored":true,"selectHosts":["name"],"limit":5},"id":1}'
```

- If you get `{"jsonrpc":"2.0","result":[...],"id":1}`, it works. The list may be empty if no client is down right now.
- **«Not authorised»** on a Zabbix older than 6.4: send the token in the body instead of the header. Take out the `-H "Authorization…"` line and add `"auth":"<TOKEN>",` before `"id":1`. If that works, the program will manage on its own: it tries the header first and then `auth`.
- **«No permissions to call "trigger.get"»:** check step 1, the API methods allow list.
- **The command hangs, or says «Connection refused»:** the VM cannot reach Zabbix. Check the address, the port, and the firewall between the VM and Zabbix.
- **The answer is empty but there are clients down:** check step 2, Read on all host groups, and the trigger's name from step 0.

After the test, clear the token from the terminal history (`history -d <number>`, or close that terminal).

## Step 6. Switch it on in the program (VM)

1. In the VM's `.env`, in the program's folder, add:

   ```
   ZABBIX_ACTIVO=1
   ZABBIX_URL=http://<ZABBIX>/api_jsonrpc.php
   ZABBIX_TOKEN=<TOKEN>
   ```

   Optional: `ZABBIX_INTERVALO_S=60` (how often it asks; minimum 30), `ZABBIX_MAX_DIAS=7` (problems open longer than this many days are left out;
   0 means no limit), and `ZABBIX_TRIGGER=<name>` if step 0 gave another name.
2. Update the program with `main`, and restart: `docker compose up -d --build`.
3. Check the log: `docker compose logs app | grep -i zabbix`. You should see **«Zabbix: live outages on, asking every 60s…»**, and then lines such as «Zabbix: 2 down client host(s), 2 de 2 ubicados».
   - If the service does not start and says **«ZABBIX_ACTIVO=1 needs ZABBIX_URL / ZABBIX_TOKEN»**, a variable is missing.
   - **«Zabbix: Zabbix no responde (…)»** means the VM cannot reach it, or the token is wrong. Go back to step 5.

## Step 7. What you will see

- **On the visor map, with no tab open:**
  - every down client, with its fibre from the house to its suspect point, pulsing, and its pin blinking;
  - **red, «corte probable»:** 2 or more down clients converge on the same splitter or fibre. The suspect mufa gets the yellow circle-and-cross marker;
  - **orange, «caído, sin confirmar»:** a single client. It may be power or the client's equipment (phase 2, with the OLT, will tell them apart).
  - A counter at the top right, «4 caídos · 1 corte probable», opens the detail.
  - It refreshes every 30 s, and when Zabbix closes the problem, the colour goes away.
- **Ubicar corte → «En vivo»:** each suspect point with its mufa, splitter, coordinate for the crew and clients (with «desde»), and the clients that could not be placed and why.
- **Ubicar corte → «Caídas masivas» → «Caídas guardadas»:** each change is kept as «[Zabbix] …», to look at it later.

## Which hosts count as clients

- Only hosts whose **name starts with a client code**: «C20810 …», «C25898- …».
- Equipment is not a fibre client, and is ignored even when it carries a code: names with **PBE…** (PBE500, PBE5AC400ISO), **PTP**, **PTMP**, **AIRPAK/AIRPACK**, **NANOSTATION…**, **FGT…** (FortiGate), **AP**, **WIFI** or **MASTER** as a word, or that start with **SU-**.
- A red «corte probable» needs 2 or more clients on the same point that went down **within 30 minutes** of each other; down months apart, each stays orange.
- Switches, OLTs («MGA-…-SW-…», «…-OLT-…») and the clients' internal servers («SRV-PDC», «BD1-…») are ignored.
- The host's site is chosen with the ID in the name if there is one («… ID245030 …»). Otherwise the rest of the name («Chinandega», «LEON») is matched with the client's KMZ lines.
- **Tip:** for clients with several sites, putting the ID in each host's name makes the placement exact.

## Switching it off

Set `ZABBIX_ACTIVO=0`, or leave it empty, in `.env`, then run `docker compose up -d`. To cut access completely, disable the token in *Users → API tokens*.

## Kayako confirms the cuts

If the VM's `.env` has the Kayako connection (`KAYAKO_DB_*`, the same one the «Tickets» view uses), every 5 minutes the program reads, read-only, the **not closed** tickets with activity in the last 30 days of:
- **Comunicaciones**, ticket type **«Fibra Óptica - Corte de Fibra»** (the new folder «Cortes de fibra» of the Tickets view);
- **Incidencias Masivas**, any type.

From the subject, the fields «Código de Cliente», «Diagnóstico», «Coordenadas» and «Service ID», the notes and every comment, it takes the client codes (C34960), the IDs (ID447050) and the coordinates.

A down client becomes **«corte confirmado»** (magenta) when:
- a ticket names its code or ID, or
- a ticket coordinate is within 300 m of its house or of its suspect point.

This happens even with a single client. «En vivo» shows each ticket, with a button that opens it in Tickets.

The folders are in `business_rules.yaml`, `kayako.carpetas` and `kayako.confirman_cortes`. Without Kayako in `.env`, nothing changes.
