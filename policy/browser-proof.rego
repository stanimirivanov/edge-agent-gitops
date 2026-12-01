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
	count(gateway.spec.template.spec.containers) == 2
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
	object.get(pod, "initContainers", []) == []
	every volume in pod.volumes {
		not "hostPath" in object.keys(volume)
	}
	every c in pod.containers {
		c.securityContext.runAsUser > 0
		c.securityContext.readOnlyRootFilesystem == true
		c.securityContext.allowPrivilegeEscalation == false
		c.securityContext.capabilities.drop == ["ALL"]
		every p in object.get(c, "ports", []) {
			object.get(p, "hostPort", 0) == 0
		}
	}
}
