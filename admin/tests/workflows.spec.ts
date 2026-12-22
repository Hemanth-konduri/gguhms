import { generateKeyPairSync, sign } from "node:crypto";
import { test, expect } from "@playwright/test";
test("GGU administration on disposable test data", async ({ page }) => {
  test.setTimeout(210000);
  page.setDefaultTimeout(9000);
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const dialog = page.getByRole("dialog");
  const field = (name: string) => dialog.getByLabel(name, { exact: true });
  const click = async (name: string) => {
    await dialog.getByRole("button", { name, exact: true }).click();
  };
  const form = async (name: string) => {
    await click(name);
    await expect(dialog).toHaveCount(0);
  };
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const snap = async (name: string) => {
    const dismiss = button("Dismiss");
    if (await dismiss.isVisible()) await expect(dismiss).toBeHidden();
    await page.mouse.move(0, 0);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({
      path: "test-results/" + name + ".png",
      animations: "disabled",
      fullPage: true,
    });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
  };
  await page.goto("/");
  await expect(button("Continue")).toBeVisible();
  await snap("login");
  await page.setViewportSize({ width: 390, height: 844 });
  await snap("phone");
  await page.setViewportSize({ width: 1440, height: 900 });
  const login = async (email: string, pwd: string) => {
    await page.getByLabel("University email").fill(email);
    await page.locator('[name="password"]').fill(pwd);
    await button("Continue").click();
    await page
      .locator('[name="otp"]')
      .fill((await page.locator(".dev strong").innerText()).trim());
    await button("Sign in").click();
    await expect(page.getByText("Hostel overview")).toBeVisible();
  };
  await login("admin@test.edu", "local-test-only");
  const panel = page.getByRole("region", { name: "Attendance overview" });
  await panel.getByRole("button", {name:"7 days"}).click();
  await expect(panel.getByText("No roll calls opened in this period.")).toBeVisible();
  await panel.getByText("View attendance report").click();
  await expect(page.getByRole("heading",{name:"Attendance reports"})).toBeVisible();
  await button("Hostels").click();
  for (const name of [
    "Boys Hostel 1",
    "Boys Hostel 2",
    "Girls Hostel 1",
    "Girls Hostel 2",
  ]) {
    await button("Add hostel").click();
    await field("Hostel name").fill(name);
    await dialog
      .getByRole("combobox", { name: "Hostel category" })
      .selectOption(name.startsWith("Boys") ? "boys" : "girls");
    await field("Hostel code").fill(name[0] + "H" + name.at(-1));
    await form("Add hostel");
    await expect(button(name)).toBeVisible();
  }
  await button("Staff").click();
  await button("Add staff member").click();
  await field("Full name").fill("Test Warden");
  await field("University email").fill("warden@test.edu");
  await dialog.locator("[name=password]").fill("local-test-only");
  await field("Boys Hostel 1").check();
  await form("Add staff member");
  await page
    .getByRole("row")
    .filter({ hasText: "Test Warden" })
    .getByRole("button", { name: "Manage" })
    .click();
  await click("Edit details and hostels");
  await field("Boys Hostel 1").uncheck();
  await field("Boys Hostel 2").check();
  await form("Save changes");
  await expect(page.locator("tbody")).toContainText("Boys Hostel 2");
  await button("Students").click();
  for (const [i, name] of [
    "Aarav Kumar",
    "Diya Reddy",
    "Arjun Rao",
    "Kavya Devi",
    "Meera Sharma",
    "Karthik Rao",
  ].entries()) {
    await button("Add student").click();
    await field("Full name").fill(name);
    await field("Roll number").fill("23CSE00" + i);
    await field("University email").fill("student" + i + "@test.edu");
    await dialog
      .locator("select")
      .selectOption({ index: [1, 3, 1, 4, 3, 1][i] });
    await dialog.getByRole("textbox", { name: "Block", exact: true }).fill("A");
    await field("Room").fill(String(101 + i));
    await form("Add student");
  }
  await expect(page.locator("tbody")).toContainText("Aarav Kumar");
  await snap("roster");
  await button("Aarav Kumar").click();
  await click("Edit student");
  await field("Room").fill("201");
  await form("Save changes");
  await expect(page.locator("tbody")).toContainText("201");
  await button("Aarav Kumar").click();
  await click("Transfer");
  await dialog.locator("select").selectOption({ label: "Boys Hostel 2" });
  await form("Confirm transfer");
  await expect(page.locator("tbody tr").first()).toContainText("Boys Hostel 2");
  await button("Overview").click();
  await expect(page.locator(".stats")).toContainText("6");
  await expect(page.locator(".distribution").first()).toContainText(
    "Boys Hostel 1",
  );
  await expect(page.locator(".operations")).toContainText(
    "No active warden · BH1, GH1, GH2",
  );
  await expect(page.locator(".operations")).toContainText(
    "Students without a linked phone",
  );
  await page.getByRole("button", { name: /Students without/ }).click();
  await expect(page.getByLabel("Filter by phone")).toHaveValue("no");
  await button("Overview").click();
  await page.getByRole("button", { name: /Active wardens/ }).click();
  await expect(page.getByLabel("Filter by role")).toHaveValue("warden");
  // Register a synthetic phone using a separate client with no admin cookies.
  const phone = await page.context().browser()!.newContext();
  const auth = "http://127.0.0.1:8107/api/v1/auth/otp/";
  const identifier = "23CSE001";
  const { dev_otp: otp } = await (
    await phone.request.post(auth + "request", { data: { identifier } })
  ).json();
  const { privateKey, publicKey } = generateKeyPairSync("ed25519");
  const verification = await phone.request.post(auth + "verify", {
    data: {
      identifier,
      otp,
      device: {
        platform: "android",
        model: "Test phone",
        device_uid: "fixture-phone",
        key_alg: "ed25519",
        public_key: Buffer.from(
          publicKey.export({ format: "jwk" }).x!,
          "base64url",
        ).toString("base64"),
        signature: sign(
          null,
          Buffer.from(identifier + ":" + otp),
          privateKey,
        ).toString("base64"),
      },
    },
  });
  expect(verification.ok()).toBeTruthy();
  const check = await phone.request.post(
    "http://127.0.0.1:8107/api/v1/biometrics/reviews",
    {
      headers: {
        Authorization: "Bearer " + (await verification.json()).access_token,
      },
      data: { kind: "manual" },
    },
  );
  expect(check.ok()).toBeTruthy();
  await phone.close();
  await button("Identity").click();
  await button("Review request").click();
  await dialog.getByRole("combobox").selectOption("confirmed");
  await field("Message to student").fill("University ID checked");
  await form("Save decision");
  await expect(page.getByText("No matching identity requests")).toBeVisible();
  await page.getByLabel("Review status").selectOption("confirmed");
  await expect(page.getByText("University ID checked")).toBeVisible();
  await button("Devices").click();
  await expect(page.locator("tbody")).toContainText("Test phone");
  await page.getByPlaceholder("Name, roll number or model").fill("23CSE001");
  await expect(button("Unlink")).toBeVisible();
  await snap("devices");
  await button("Unlink").click();
  await form("Unlink phone");
  await expect(page.getByText("No matching phones")).toBeVisible();
  await page.getByLabel("Device status").selectOption("revoked");
  await expect(page.locator("tbody")).toContainText("Test phone");
  await expect(button("Unlink")).toHaveCount(0);
  await button("Overview").click();
  await page.locator(".actionName").first().click();
  await expect(
    page.getByRole("searchbox", { name: /Filter by action/ }),
  ).not.toHaveValue("");
  await button("Overview").click();
  await expect(page.locator(".actionName").first()).toBeVisible();
  await snap("dashboard");
  await page.setViewportSize({ width: 390, height: 844 });
  await snap("dashboard-mobile");
  await button("Open navigation").click();
  await button("Students").click();
  await expect(button("Aarav Kumar")).toBeVisible();
  await snap("roster-mobile");
  await page.setViewportSize({ width: 1280, height: 800 });
  await button("Hostels").click();
  await page.getByLabel("Filter category").selectOption("Boys");
  await expect(page.locator("tbody tr")).toHaveCount(2);
  await button("View blocks for Boys Hostel 2").click();
  await button("Add block").click();
  await field("Block name").fill("A Block");
  await field("Block code").fill("a");
  await form("Add block");
  await button("Rename").click();
  await field("Block name").fill("Krishna Block");
  await form("Save changes");
  await expect(page.locator("tbody")).toContainText("Krishna Block");
  await snap("blocks");
  await page.setViewportSize({ width: 390, height: 844 });
  await snap("blocks-mobile");
  await page.setViewportSize({ width: 1280, height: 800 });
  await button("Rooms & beds").click();
  const inventory = page.getByLabel("Room inventory hostel");
  await inventory.selectOption({ label: "Boys Hostel 2" });
  for (const [floor, no] of [
    ["0", "101"],
    ["1", "201"],
  ]) {
    await button("Add floor").click();
    await field("Floor number").fill(floor);
    await field("Floor name").fill(
      floor === "0" ? "Ground floor" : "First floor",
    );
    await form("Create floor");
    await expect(page.locator(".floorList")).toContainText(
      floor === "0" ? "Ground floor" : "First floor",
    );
    if (floor === "0") {
      await button("Deactivate").click();
      await form("Deactivate");
      await expect(button("Add room")).toBeDisabled();
      await button("Activate").click();
      await form("Activate");
      await button("Rename").click();
      await field("Floor name").fill("Ground level");
      await form("Save changes");
      await expect(page.locator(".floorList")).toContainText("Ground level");
    }
    await button("Add room").click();
    await dialog
      .getByRole("combobox", { name: "Block", exact: true })
      .selectOption("A");
    await dialog
      .getByRole("combobox", { name: "Floor", exact: true })
      .selectOption(floor);
    await field("Room number").fill(no);
    await field("Bed capacity").fill("2");
    await form("Create room");
    await expect(page.locator("tbody")).toContainText("A / " + no);
  }
  await button("Review students").click();
  await page.getByLabel("Filter by block").selectOption("A");
  await expect(button("Aarav Kumar")).toHaveCount(0);
  await page.getByLabel("Filter by block").selectOption("");
  await button("Aarav Kumar").click();
  await click("Assign bed");
  await dialog
    .getByRole("combobox", { name: "Room with free beds", exact: true })
    .selectOption({ index: 1 });
  await dialog
    .getByRole("combobox", { name: "Bed", exact: true })
    .selectOption("1");
  await form("Assign bed");
  await button("Back to rooms").click();
  await expect(page.locator(".roomSummary")).toContainText("25.0%");
  await button("Residents (1)").click();
  await button("Aarav Kumar").click();
  await click("Move bed");
  await dialog
    .getByRole("combobox", { name: "Room with free beds", exact: true })
    .selectOption({ index: 2 });
  await dialog
    .getByRole("combobox", { name: "Bed", exact: true })
    .selectOption("2");
  await form("Move bed");
  await expect(page.locator("tbody")).toContainText("Bed 2");
  await button("Aarav Kumar").click();
  await dialog.getByRole("tab", { name: "Placements" }).click();
  await expect(dialog.locator(".placementEntry")).toHaveCount(2);
  await expect(dialog.locator(".placementEntry").first()).toContainText(
    "Bed 2",
  );
  await expect(dialog.locator(".placementEntry").last()).toContainText("Bed 1");
  await snap("placements");
  await page.setViewportSize({ width: 390, height: 844 });
  await snap("placements-phone");
  await page.setViewportSize({ width: 1440, height: 900 });
  await click("Close");
  await button("Rooms & beds").click();
  await inventory.selectOption({ label: "Boys Hostel 2" });
  await page
    .locator(".floorLine")
    .filter({ hasText: "First floor" })
    .getByRole("button", { name: "Show rooms" })
    .click();
  await expect(page.getByLabel("Filter by floor")).toHaveValue("1");
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await button("Edit room").click();
  await field("Bed capacity").fill("3");
  await form("Save room");
  await expect(page.locator(".roomSummary")).toContainText("20.0%");
  await expect(
    page.locator(".floorLine").filter({ hasText: "First floor" }),
  ).toContainText("1 / 3 occupied");
  await page.getByLabel("Filter by floor").selectOption("");
  await snap("rooms");
  const downloading = page.waitForEvent("download");
  await button("Export Excel").click();
  expect((await downloading).suggestedFilename()).toBe("occupancy.xlsx");
  await page.setViewportSize({ width: 390, height: 844 });
  await snap("rooms-mobile");
  await page.setViewportSize({ width: 1280, height: 800 });
  await page
    .locator("tbody tr")
    .last()
    .getByRole("button", { name: "Beds", exact: true })
    .click();
  await click("View residents");
  await expect(button("Aarav Kumar")).toBeVisible();
  await button("Location rules").click();
  await page
    .getByLabel("Hostel", { exact: true })
    .selectOption({ label: "Boys Hostel 2" });
  await expect(page.getByLabel("Location rule area")).toContainText(
    "Krishna Block",
  );
  await expect(button("Use 3 survey corners")).toHaveCount(0);
  for (const [i, lat, lng] of [
    [1, 17, 81],
    [2, 17, 81.001],
    [3, 17.001, 81],
  ]) {
    await page.getByLabel("Latitude " + i).fill(String(lat));
    await page.getByLabel("Longitude " + i).fill(String(lng));
  }
  await page.getByLabel("Access point IDs").fill("10:22:33:44:55:66");
  page.once("dialog", (dialog) => dialog.accept());
  await button("Approve rules").click();
  await expect(page.getByText("Active · Version 1")).toBeVisible();
  await snap("location");
  const preview = page.getByRole("img", { name: /Boundary preview/ });
  if (await preview.isVisible()) {
    expect((await preview.boundingBox())!.height).toBeGreaterThan(140);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await snap("location-mobile");
  await page.setViewportSize({ width: 1280, height: 800 });
  page.once("dialog", (dialog) => dialog.accept());
  await button("Suspend checks").click();
  await expect(page.getByText("Suspended · Version 2")).toBeVisible();
  await button("Pilot survey").click();
  await expect(page.getByText("What the survey shows")).toBeVisible();
  await button("Audit log").click();
  await page.getByRole("tab", { name: "Security center" }).click();
  await expect(page.getByText("Active rate-limit buckets")).toBeVisible();
  await page.getByRole("tab", { name: /^Audit log/ }).click();
  await page.getByRole("button", { name: "Details" }).first().click();
  await click("Close");
  await button("Phone changes").click();
  await expect(page.getByText("No matching phone changes")).toBeVisible();
  await button("System").click();
  await expect(page.getByText("Database record summary")).toBeVisible();
  await expect(page.getByText("Expected 0020, found 0020. Room assignments available.")).toBeVisible();
  await snap("system");
  for (const [menu, title] of [
    ["Leaves & outings", "Leaves & outings"],
    ["Roll calls", "Roll-call planner"],
    ["Reports", "Attendance reports"],
    ["Absentee emails", "Absentee emails"],
    ["Corrections", "Attendance corrections"],
  ]) {
    await button(menu).click();
    await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
  }
  await expect(page.getByText("No requests awaiting review.")).toBeVisible();
  const findResult = async (term: string, group: string) => {
    await button("Global search").click();
    await dialog.getByRole("searchbox").fill(term);
    await dialog
      .locator("section")
      .filter({ has: page.getByRole("heading", { name: group, exact: true }) })
      .locator(".globalItem")
      .first()
      .click();
  };
  await findResult("Aarav", "Students");
  await dialog.getByRole("tab", { name: /History/ }).click();
  await expect(dialog.getByText(/transfer/i).first()).toBeVisible();
  await click("Close");
  await findResult("Test Warden", "Staff");
  await dialog.getByRole("tab", { name: /Activity/ }).click();
  await expect(dialog.getByText("staff updated")).toBeVisible();
  await click("Close");
  await findResult("Test phone", "Devices");
  await expect(dialog.getByText("Search match")).toBeVisible();
  await click("Close");
  await button("Staff").click();
  const manage = page
    .getByRole("row")
    .filter({ hasText: "Test Warden" })
    .getByRole("button", { name: "Manage" });
  await manage.click();
  await click("Edit details and hostels");
  await field("Boys Hostel 2").uncheck();
  await field("Krishna Block (A)").check();
  await snap("block-access");
  await form("Save changes");
  await expect(page.locator("tbody")).toContainText(
    "Boys Hostel 2 / Krishna Block",
  );
  await button("Add staff member").click();
  await field("Full name").fill("Test Chief");
  await field("University email").fill("chief@test.edu");
  await dialog.locator("[name=password]").fill("local-test-only");
  await dialog
    .getByRole("combobox", { name: "Role", exact: true })
    .selectOption("chief_warden");
  await field("Girls hostels").check();
  await form("Add staff member");
  await expect(page.locator("tbody")).toContainText(
    "Girls hostels · Read only",
  );
  await button("Coverage").click();
  await button("Schedule coverage").click();
  const chooseCoverage = (name: string) =>
    dialog.getByRole("combobox", { name, exact: true });
  await chooseCoverage("Hostel").selectOption({ label: "Boys Hostel 1" });
  await chooseCoverage("Area").selectOption("whole");
  await chooseCoverage("Covering Warden").selectOption({ index: 1 });
  await field("End (IST)").fill("2035-01-01T12:00");
  await field("Reason").fill("Weekend rotation");
  await form("Schedule coverage");
  await expect(page.locator(".coverState")).toHaveText("active");
  await snap("coverage");
  await page.setViewportSize({ width: 390, height: 844 });
  await snap("coverage-phone");
  await page.setViewportSize({ width: 1440, height: 900 });
  await button("Cancel coverage").click();
  await field("Cancellation reason").fill("Early return");
  await form("Confirm cancellation");
  await expect(page.locator(".coverState")).toHaveText("cancelled");
  await expect(page.locator(".coverDetail")).toContainText("Early return");
  await page.reload();
  await expect(button("Overview")).toBeVisible();
  const otherTab = await page.context().newPage();
  await otherTab.goto("/");
  await expect(otherTab.getByText("Hostel overview")).toBeVisible();
  await button("Sign out").click();
  await form("Sign out");
  await expect(otherTab.getByRole("button", { name: "Continue" })).toBeVisible();
  await expect(otherTab.getByText("Hostel overview")).toHaveCount(0);
  await otherTab.close();
  await login("warden@test.edu", "local-test-only");
  await expect(button("Corrections")).toHaveCount(0);
  await expect(button("Absentee emails")).toHaveCount(0);
  await expect(button("Coverage")).toHaveCount(0);
  await expect(button("Staff")).toHaveCount(0);
  await expect(button("Devices")).toHaveCount(0);
  await expect(button("System")).toHaveCount(0);
  await expect(page.locator(".operations")).toHaveCount(0);
  const hostelRows = page
    .locator(".distribution")
    .filter({ has: page.locator(".code") });
  await expect(hostelRows).toHaveCount(1);
  await expect(hostelRows).toContainText("Boys Hostel 2");
  await expect(page.getByText(/beds occupied \(/).first()).toBeVisible();
  await button("Students").click();
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await button("Aarav Kumar").click();
  await expect(dialog.getByRole("tab", { name: "Placements" })).toHaveCount(0);
  await expect(button("Transfer")).toHaveCount(0);
  await click("Close");
  await button("Change password").click();
  await dialog.locator("[name=current_password]").fill("local-test-only");
  await dialog.locator("[name=password]").fill("updated-test-only");
  await dialog.locator("[name=confirm]").fill("updated-test-only");
  await form("Change password");
  await login("warden@test.edu", "updated-test-only");
  await button("Sign out").click();
  await form("Sign out");
  await login("chief@test.edu", "local-test-only");
  await expect(panel.getByText(/Assigned categories/)).toBeVisible();
  await expect(panel.getByText(/All pending corrections/)).toHaveCount(0);
  await expect(button("Corrections")).toHaveCount(0);
  await expect(button("Absentee emails")).toHaveCount(0);
  await expect(button("Coverage")).toHaveCount(0);
  await expect(hostelRows).toHaveCount(2);
  await expect(hostelRows.first()).toContainText("Girls Hostel");
  await button("Students").click();
  await expect(button("Add student")).toHaveCount(0);
  await expect(button("Aarav Kumar")).toHaveCount(0);
  expect(errors).toEqual([]);
});
