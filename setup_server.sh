function run_client_side()
(
	set -exo pipefail

	# deploy infrastructure (Oracle Cloud)
	terraform -chdir=terraform/oci init
	terraform -chdir=terraform/oci plan
	terraform -chdir=terraform/oci apply -auto-approve
	export SERVER_IP_ADDR=$(terraform -chdir=terraform/oci output server_ip_addr | sed 's/\"//g')

	echo "Waiting for server to come online..."
	until ssh -o ConnectTimeout=5 -o StrictHostKeyChecking=accept-new ubuntu@$SERVER_IP_ADDR true 2>/dev/null; do
		sleep 5
	done

	# setup user on server
	ssh ubuntu@$SERVER_IP_ADDR -t "sudo useradd -m $USER && sudo adduser $USER sudo && sudo cp -r ~/.ssh /home/$USER/ && sudo chown -R $USER:$USER /home/$USER && sudo chsh $USER -s /bin/bash && echo \"$USER ALL=(ALL) NOPASSWD: ALL\" | sudo tee -a /etc/sudoers"
	# The server only downloads this repo, so it gets its own key instead of a copy of yours.
	ssh $SERVER_IP_ADDR 'ssh-keygen -q -t ed25519 -N "" -C nabicat-server -f ~/.ssh/id_ed25519'
	# assuming the local .env file is appropriately populated
	scp .env $SERVER_IP_ADDR:~/.env

	{ set +x; } 2>/dev/null
	echo "Add this as a deploy key, without write access, at https://github.com/quitefrankli/nabicat/settings/keys"
	ssh $SERVER_IP_ADDR 'cat ~/.ssh/id_ed25519.pub'
)

function run_server_side()
(
	set -exo pipefail

	# run_client_side copies .env to ~/.env before the repo is cloned (a clone
	# needs an empty target), but the app and update_server.sh read the
	# checkout's .env, so move it in.
	if [ ! -f .env ] && [ -f ~/.env ]; then
		mv ~/.env .env
		chmod 600 .env
	fi

	# Must match RUNTIME_DIR in update_server.sh: the interpreter and Deno live
	# outside home directories so the unprivileged app user can run them.
	RUNTIME_DIR=/opt/nabicat

	function setup_python()
	{
		sudo install -d -o "$USER" -g "$USER" -m 755 "$RUNTIME_DIR"
		export UV_PYTHON_INSTALL_DIR="${RUNTIME_DIR}/python"
		curl --fail --silent --show-error --location https://astral.sh/uv/install.sh | UV_NO_MODIFY_PATH=1 sh
		export PATH="$HOME/.local/bin:${RUNTIME_DIR}/deno/bin:/usr/local/bin:/usr/bin:/bin"
		# Private git dependencies need the read-only token from .env (see
		# install_runtime_requirements in update_server.sh). xtrace is off so the
		# token is never echoed.
		{ set +x; } 2>/dev/null
		local token
		token=$(sed -nE 's/^(export[[:space:]]+)?PRIVATE_DEPS_TOKEN=//p' .env 2>/dev/null | tail -n 1 | tr -d "\"'")
		if [ -z "$token" ]; then
			echo "PRIVATE_DEPS_TOKEN is missing from .env"
			exit 1
		fi
		GIT_CONFIG_COUNT=1 \
			GIT_CONFIG_KEY_0="url.https://x-access-token:${token}@github.com/quitefrankli/.insteadOf" \
			GIT_CONFIG_VALUE_0="https://github.com/quitefrankli/" \
			uv sync --locked --no-dev --group external --managed-python
		set -x
		deno_version=$(.venv/bin/python -c 'from web_app.config import ConfigManager; print(ConfigManager().deno_version)')
		curl --fail --silent --show-error --location https://deno.land/install.sh | DENO_INSTALL="${RUNTIME_DIR}/deno" sh -s -- "$deno_version" --no-modify-path
	}

	# The web app, key-holder and scheduled jobs run as an unprivileged app
	# user. It can read the checkout and .env but not change them, has no sudo,
	# and may only start the deployment units, which run as this deploy user.
	function setup_app_user()
	{
		local host_config app_user lock_path spool_dir deploy_unit deploy_patch_unit allowed_units
		mapfile -t host_config < <(.venv/bin/python - <<'PY'
from web_app.config import ConfigManager

config = ConfigManager()
print(config.app_user)
print(config.deployment_lock_path)
print(config.deployment_unit_name)
print(config.deployment_patch_unit_name)
print(config.deployment_patches_enabled)
PY
		)
		app_user="${host_config[0]}"
		lock_path="${host_config[1]}"
		spool_dir=$(dirname "$lock_path")
		deploy_unit="${host_config[2]%@.service}"
		deploy_patch_unit="${host_config[3]%@.service}"
		# Patch deployments are off by default (see ConfigManager); only then
		# may the app user start their unit.
		allowed_units="$deploy_unit"
		if [[ "${host_config[4]}" == "True" ]]; then
			allowed_units="${deploy_unit}|${deploy_patch_unit}"
		fi

		if ! id "$app_user" >/dev/null 2>&1; then
			sudo useradd --system --create-home --shell /usr/sbin/nologin "$app_user"
		fi
		sudo chmod 700 "/home/${app_user}"
		if ! sudo -u "$app_user" test -r "$(pwd -P)/pyproject.toml"; then
			echo "${app_user} cannot read this checkout: clone it outside home directories, e.g. /srv/nabicat"
			exit 1
		fi
		# The deploy user shares the app group for the lock and spooled patches.
		sudo usermod -aG "$app_user" "$USER"
		sudo install -d -o "$app_user" -g "$app_user" -m 2770 "$spool_dir"
		# Created up front with group access: if a scheduled job (umask 077)
		# created it first, the deploy user could not open it.
		sudo install -o "$USER" -g "$app_user" -m 660 /dev/null "$lock_path"
		# The app never needs instance metadata; blocking it stops SSRF from
		# reaching cloud credentials. setup_certs persists the rules.
		sudo iptables -C OUTPUT -d 169.254.169.254/32 -m owner --uid-owner "$app_user" -j REJECT 2>/dev/null \
			|| sudo iptables -I OUTPUT 1 -d 169.254.169.254/32 -m owner --uid-owner "$app_user" -j REJECT
		sudo chgrp "$app_user" .env
		chmod 640 .env
		sudo tee /etc/polkit-1/rules.d/60-nabicat-deploy.rules >/dev/null <<RULE
// Lets ${app_user} start a deployment, and nothing else, without sudo.
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.systemd1.manage-units" &&
        subject.user == "${app_user}" &&
        action.lookup("verb") == "start" &&
        /^(${allowed_units})@[0-9a-f-]{36}\.service\$/.test(action.lookup("unit"))) {
        return polkit.Result.YES;
    }
});
RULE
	}

	function setup_certs()
	{
		DOMAIN=nabicat.site
		EMAIL="${CERTBOT_EMAIL:?CERTBOT_EMAIL is required}"
		
		# OCI Ubuntu images ship with iptables rules that block incoming traffic at the OS level (separate from the security list)
	  	sudo apt install -y iptables-persistent
		sudo iptables -I INPUT -p tcp --dport 80 -j ACCEPT
		sudo iptables -I INPUT -p tcp --dport 443 -j ACCEPT
		sudo netfilter-persistent save

		# apt's certbot ships a systemd timer (certbot.timer) that auto-renews twice daily.
		# Pre/post hooks are persisted into /etc/letsencrypt/renewal/<domain>.conf so
		# `certbot renew` cycles nginx automatically on each renewal.
		sudo apt install -y certbot
		sudo systemctl stop nginx
		sudo certbot certonly --standalone -d $DOMAIN --staple-ocsp -m $EMAIL --agree-tos \
			--pre-hook "systemctl stop nginx" \
			--post-hook "systemctl start nginx"
		sudo cp nabicat.conf /etc/nginx/conf.d/
	}

	# The key-holder keeps the data key in memory; swap could page it to disk.
	if [ -n "$(swapon --noheadings)" ]; then
		echo "Swap is active: disable it before installing the key-holder"
		exit 1
	fi

	sudo apt update
	sudo apt install -y nginx ffmpeg nodejs npm redis-server curl unzip
	sudo npm install -g @rynfar/meridian @anthropic-ai/claude-code
	setup_python
	setup_app_user
	setup_certs
	sudo systemctl start nginx
	sudo systemctl enable nginx
	# sudo systemctl status nginx

	bash update_server.sh
)