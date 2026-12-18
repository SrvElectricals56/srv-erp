(() => {
	if (window.location.pathname.replace(/\/$/, "") !== "/login") return;

	const initializeOtpLogin = () => {
		const form = document.querySelector(".for-login form.form-login");
		const identifierInput = document.querySelector("#login_email");
		const actions = form?.querySelector(".page-card-actions");
		if (!form || !identifierInput || !actions || form.querySelector(".srv-otp-login")) return;

		identifierInput.placeholder = "Email or mobile number";

		const panel = document.createElement("div");
		panel.className = "srv-otp-login";
		panel.style.display = "flex";
		panel.style.flexDirection = "column";
		panel.style.width = "100%";
		panel.style.marginTop = "10px";
		panel.style.rowGap = "0.75rem";

		const requestButton = document.createElement("button");
		requestButton.type = "button";
		requestButton.className = "btn btn-sm btn-primary btn-block btn-login";
		requestButton.textContent = "Login with OTP";

		const otpBoxes = Array.from({ length: 6 }, (_, index) => {
			const input = document.createElement("input");
			input.type = "text";
			input.inputMode = "numeric";
			input.maxLength = 6;
			input.autocomplete = index === 0 ? "one-time-code" : "off";
			input.className = "form-control text-center";
			input.style.width = "2.75rem";
			input.setAttribute("aria-label", `OTP digit ${index + 1}`);
			input.hidden = true;
			return input;
		});

		const otpRow = document.createElement("div");
		otpRow.className = "d-flex justify-content-center";
		otpRow.style.gap = "0.5rem";
		otpRow.style.margin = "0.5rem 0 0.25rem";
		otpBoxes.forEach((input) => otpRow.append(input));

		const verifyButton = document.createElement("button");
		verifyButton.type = "button";
		verifyButton.className = "btn btn-primary btn-block mt-2";
		verifyButton.textContent = "Verify OTP";
		verifyButton.hidden = true;

		const status = document.createElement("p");
		status.className = "text-muted small mt-2";
		status.setAttribute("role", "status");
		panel.append(requestButton, otpRow, verifyButton, status);
		actions.after(panel);

		const setOtp = (value) => {
			const digits = String(value || "").replace(/\D/g, "").slice(0, 6);
			otpBoxes.forEach((input, index) => {
				input.value = digits[index] || "";
			});
		};

		otpBoxes.forEach((input, index) => {
			input.addEventListener("input", () => {
				const digits = input.value.replace(/\D/g, "");
				if (digits.length > 1) {
					setOtp(digits);
					otpBoxes[Math.min(digits.length, 5)].focus();
					return;
				}
				input.value = digits;
				if (digits && index < otpBoxes.length - 1) otpBoxes[index + 1].focus();
			});
			input.addEventListener("keydown", (event) => {
				if (event.key === "Backspace" && !input.value && index > 0) otpBoxes[index - 1].focus();
				if (event.key === "ArrowLeft" && index > 0) otpBoxes[index - 1].focus();
				if (event.key === "ArrowRight" && index < 5) otpBoxes[index + 1].focus();
			});
			input.addEventListener("paste", (event) => {
				event.preventDefault();
				setOtp(event.clipboardData.getData("text"));
				otpBoxes[5].focus();
			});
		});

		const setBusy = (busy) => {
			requestButton.disabled = busy;
			verifyButton.disabled = busy;
		};

		requestButton.addEventListener("click", async () => {
			const identifier = identifierInput.value.trim();
			if (!identifier) {
				status.textContent = "Enter your email address or mobile number first.";
				identifierInput.focus();
				return;
			}

			setBusy(true);
			status.textContent = "Requesting development OTP…";
			try {
				const result = await frappe.call({
					method: "srv_erp.login_otp.request_login_otp",
					args: { identifier },
				});
				const otp = result.message.otp;
				otpBoxes.forEach((input) => (input.hidden = false));
				verifyButton.hidden = false;
				setOtp(otp);
				status.textContent = `Development OTP: ${otp}`;
				otpBoxes[5].focus();
			} catch (error) {
				status.textContent = error.message || "Could not request an OTP.";
			} finally {
				setBusy(false);
			}
		});

		verifyButton.addEventListener("click", async () => {
			const otp = otpBoxes.map((input) => input.value).join("");
			if (otp.length !== 6) {
				status.textContent = "Enter all 6 OTP digits.";
				otpBoxes.find((input) => !input.value)?.focus();
				return;
			}

			setBusy(true);
			status.textContent = "Verifying OTP…";
			try {
				const result = await frappe.call({
					method: "srv_erp.login_otp.verify_login_otp",
					args: { identifier: identifierInput.value.trim(), otp },
				});
				const redirect = frappe.utils.sanitise_redirect(
					frappe.utils.get_url_arg("redirect-to")
				);
				window.location.assign(redirect || result.home_page || "/app");
			} catch (error) {
				status.textContent = error.message || "Could not verify the OTP.";
			} finally {
				setBusy(false);
			}
		});
	};

	if (document.readyState === "loading") {
		document.addEventListener("DOMContentLoaded", initializeOtpLogin, { once: true });
	} else {
		initializeOtpLogin();
	}
})();
