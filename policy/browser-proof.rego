package main

resources(kind, name) := [r | some entry in input; r := entry.contents; r.kind == kind; r.metadata.name == name]

gateway := resources("Deployment", "browser-gateway")[0]
ui := resources("Deployment", "browser-ui")[0]
frontdoor := resources("Service", "browser-gateway")[0]
ui_service := resources("Service", "browser-ui")[0]

container(deployment, name) := [c | some c in deployment.spec.template.spec.containers; c.name == name][0]

deny contains "Expected only the browser proof namespace, proxy config, two Deployments and two Services" if {
	count(input) != 6
}

deny contains "Expected one restricted browser proof namespace" if {
	count(resources("Namespace", "edgeagent-browser-proof")) != 1
}

deny contains "Expected one of each browser proof Deployment and Service" if {
	some name in ["browser-gateway", "browser-ui"]
	some kind in ["Deployment", "Service"]
	count(resources(kind, name)) != 1
}

deny contains "The profile may only contain resources for its restricted proof namespace" if {
	some entry in input
	r := entry.contents
	not proof_resource(r)
}

proof_resource(r) if {
	r.kind == "Namespace"
	r.metadata.name == "edgeagent-browser-proof"
	r.metadata.labels["pod-security.kubernetes.io/enforce"] == "restricted"
	r.metadata.labels["pod-security.kubernetes.io/enforce-version"] == "v1.35"
}

proof_resource(r) if {
	r.kind in {"ConfigMap", "Deployment", "Service"}
	r.metadata.namespace == "edgeagent-browser-proof"
}

deny contains "Gateway browser listener must use literal pod loopback" if {
	c := container(gateway, "gateway")
	[e.value | some e in c.env; e.name == data.gateway.runtime.listener.addressEnvironment] != ["127.0.0.1:8081"]
}

deny contains "Gateway browser session and its only proxy must share one restricted pod" if {
	not gateway_pod
}

gateway_pod if {
	gateway.spec.replicas == data.gateway.runtime.sessions.replicas
	gateway.spec.strategy.type == "Recreate"
	count(gateway.spec.template.spec.containers) == gateway_containers
	c := container(gateway, "gateway")
	c.args == array.slice(data.gateway.runtime.command, 1, count(data.gateway.runtime.command))
	object.get(c, "command", []) == []
	object.get(c, "ports", []) == []
	proxy := container(gateway, "proxy")
	proxy.image == "docker.io/library/nginx@sha256:8c950211a641ec5b23f265450517001f6bcca533666120ebe36cb4cff3d00a55"
	proxy.ports == [{"name": "https", "containerPort": 8443}]
}

deny contains "Render the exact authenticated Gateway and UI image digests" if {
	some release in ["gateway", "ui"]
	not binds_release(release)
}

binds_release(release) if {
	deployment := resources("Deployment", sprintf("browser-%s", [release]))[0]
	c := container(deployment, release)
	verified := {"gateway": data.gateway, "ui": data.ui}[release]
	c.image == sprintf("%s@%s", [verified.image.repository, verified.image.digest])
	c.securityContext.runAsUser == verified.runtime.runAsUser
	c.securityContext.runAsGroup == verified.runtime.runAsGroup
	c.securityContext.readOnlyRootFilesystem == verified.runtime.readOnlyRootFilesystem
}

deny contains "The UI pod may run only the authenticated UI image" if {
	count(ui.spec.template.spec.containers) != 1
}

deny contains "The Gateway Service must publish only the HTTPS proxy port" if {
	not proxy_service
}

proxy_service if {
	frontdoor.spec.type == "ClusterIP"
	frontdoor.spec.selector == {"app": "browser-gateway"}
	frontdoor.spec.ports == [{"name": "https", "port": 443, "targetPort": "https"}]
	ui_service.spec.type == "ClusterIP"
	ui_service.spec.selector == {"app": "browser-ui"}
	ui_service.spec.ports == [{"name": "http", "port": 8080, "targetPort": "http"}]
}

deny contains sprintf("%s must use restricted pod settings", [name]) if {
	some name in ["browser-gateway", "browser-ui"]
	d := resources("Deployment", name)[0]
	not restricted(d.spec.template.spec)
}

restricted(pod) if {
	pod.automountServiceAccountToken == false
	pod.securityContext.runAsNonRoot == true
	pod.securityContext.seccompProfile.type == "RuntimeDefault"
	object.get(pod, "hostNetwork", false) == false
	every volume in pod.volumes {
		not "hostPath" in object.keys(volume)
	}
	every c in array.concat(pod.containers, object.get(pod, "initContainers", [])) {
		c.securityContext.runAsUser > 0
		root_policy(c)
		c.securityContext.allowPrivilegeEscalation == false
		object.get(c.securityContext, "privileged", false) == false
		c.securityContext.capabilities.drop == ["ALL"]
		every p in object.get(c, "ports", []) {
			object.get(p, "hostPort", 0) == 0
		}
	}
}

gateway_containers := 2 if not data.browser_sign_in

gateway_containers := 5 if data.browser_sign_in

root_policy(c) if c.securityContext.readOnlyRootFilesystem == true

root_policy(c) if {
	data.browser_sign_in
	c.name == "keycloak"
}

deny contains "Init containers are reserved for the signed-in fixture restore" if {
	some name in ["browser-gateway", "browser-ui"]
	d := resources("Deployment", name)[0]
	count(object.get(d.spec.template.spec, "initContainers", [])) > 0
	not permitted_fixture_init(name)
}

permitted_fixture_init(name) if {
	data.browser_sign_in
	name == "browser-gateway"
}

deny contains "The sign-in profile requires pinned loopback-only fixture dependencies" if {
	data.browser_sign_in
	not sign_in_fixture
}

sign_in_fixture if {
	pod := gateway.spec.template.spec
	pod.hostAliases == [{"ip": "127.0.0.1", "hostnames": ["keycloak-proof.test"]}]
	count(pod.initContainers) == 1
	restore := pod.initContainers[0]
	restore.name == "restore-market-fixture"
	restore.image == container(gateway, "proxy").image
	keycloak := container(gateway, "keycloak")
	keycloak.image == "quay.io/keycloak/keycloak@sha256:7e66a96e4739239070aeaf72e4c5decf0f7f682cfc725b9f7ea2b336eaba38b3"
	"--import-realm" in keycloak.args
	"--http-host=127.0.0.1" in keycloak.args
	"--http-enabled=false" in keycloak.args
	"--https-port=9443" in keycloak.args
	"--hostname=https://keycloak-proof.test:9443" in keycloak.args
	pg := container(gateway, "postgres")
	pg.image == "docker.io/library/postgres@sha256:1a0c23d53c1ad77468c8653fa6eed4f4105cfbef9e6f027bc1dfeb16949a8c29"
	pg.args == ["postgres", "-c", "listen_addresses=127.0.0.1"]
	projector := container(gateway, "projector")
	projector.image == "ghcr.io/stanimirivanov/edge-agent-audit-projector@sha256:3b8b068638fd666455566cbcc56397c8aebf7822f7dae5a815801326ec8e0f90"
	projector.args == ["serve"]
	[e.value | some e in projector.env; e.name == "EDGEAGENT_PROJECTOR_LISTEN"] == ["127.0.0.1:19090"]
}
