package main

repo := "https://github.com/stanimirivanov/edge-agent-gitops.git"
consumer := "edgeagent-browser-argo"
system := sprintf("%s-gitops-system", [consumer])
workload := sprintf("%s-apps", [consumer])
destination := {"server": "https://kubernetes.default.svc", "namespace": workload}
project := [entry.contents | some entry in input; entry.contents.kind == "AppProject"][0]
app := [entry.contents | some entry in input; entry.contents.kind == "Application"][0]
bootstrap := [entry.contents | some entry in input; entry.contents.kind == "List"][0]
delegation := [entry.contents | some entry in input; entry.contents.consumer == consumer][0]

deny contains "Expected exactly the reviewed project, application and bootstrap inputs" if {
	not scoped_inputs
}

scoped_inputs if {
	count(input) == 4
	project.apiVersion == "argoproj.io/v1alpha1"
	project.metadata == {"name": "signed-browser", "namespace": system}
	app.apiVersion == "argoproj.io/v1alpha1"
	app.metadata == {"name": "signed-browser-v010", "namespace": system}
	object.keys(app) == {"apiVersion", "kind", "metadata", "spec"}
	object.keys(project) == {"apiVersion", "kind", "metadata", "spec"}
	bootstrap.apiVersion == "v1"
	count(bootstrap.items) == 2
	{ns.metadata.name | some ns in bootstrap.items} == {workload, sprintf("%s-releases", [consumer])}
	every ns in bootstrap.items {
		ns.apiVersion == "v1"
		ns.kind == "Namespace"
		object.keys(ns) == {"apiVersion", "kind", "metadata"}
		object.keys(ns.metadata) == {"name", "labels"}
		ns.metadata.labels == {
			"app.kubernetes.io/managed-by": consumer,
			"k8s-infrastructure.io/consumer": consumer,
			"pod-security.kubernetes.io/enforce": "restricted",
			"pod-security.kubernetes.io/enforce-version": "v1.35",
		}
	}
	delegation == {
		"consumer": consumer,
		"workloadNamespaces": [workload],
		"approvedTemplates": ["browser-qualification"],
	}
}

deny contains "AppProject must allow exactly one repository and destination" if {
	not exact_project
}

exact_project if {
	project.spec.sourceRepos == [repo]
	project.spec.destinations == [destination]
	object.keys(project.spec) == {
		"description", "sourceRepos", "destinations", "clusterResourceWhitelist", "namespaceResourceWhitelist",
	}
}

deny contains "AppProject must deny cluster-scoped resources" if {
	project.spec.clusterResourceWhitelist != []
}

deny contains "AppProject may reconcile only browser workload kinds" if {
	project.spec.namespaceResourceWhitelist != [
		{"group": "", "kind": "ConfigMap"},
		{"group": "", "kind": "Service"},
		{"group": "apps", "kind": "Deployment"},
	]
}

deny contains "Application must pin one reviewed Git revision" if {
	not pinned_source
}

pinned_source if {
	app.spec.project == project.metadata.name
	app.spec.destination == destination
	object.keys(app.spec) == {"project", "source", "destination", "syncPolicy"}
	source := app.spec.source
	object.keys(source) == {"repoURL", "targetRevision", "path", "kustomize"}
	source.repoURL == repo
	source.path == "profiles/browser-proof"
	regex.match("^[a-f0-9]{40}$", source.targetRevision)
	source.kustomize.namespace == workload
	object.keys(source.kustomize) == {"namespace", "patches"}
	count(source.kustomize.patches) == 1
	patch := source.kustomize.patches[0]
	object.keys(patch) == {"target", "patch"}
	patch.target == {"version": "v1", "kind": "Namespace", "name": "edgeagent-browser-proof"}
	yaml.unmarshal(patch.patch) == {
		"apiVersion": "v1",
		"kind": "Namespace",
		"metadata": {"name": "edgeagent-browser-proof"},
		"$patch": "delete",
	}
}

deny contains "Application must use explicit sync without automated pruning" if {
	app.spec.syncPolicy != {"syncOptions": ["FailOnSharedResource=true"]}
}
